"""Persistent records for orchestrating-work: the lead, its goals and each run's parent link, written so a crash
leaves either the old state or a named pending operation, checkpointed to storage that survives losing the
workspace, and read back as a resume card of at most 4,096 UTF-8 bytes.

Layout, relative to the .orchestrate/ folder that holds the run workspaces (references/recovery.md):

  leads/<id>.json        the lead: handle, status, revisions, epoch, store, host hook capability
  goals/<id>.json        a goal: its lead, outcome, criteria and accepted evidence
  <slug>/parent.json     a run's goal; the run's own state.json keeps its schema
  journal/<op>.json      a write that spans records, applied before anything reads them

Parents are named in one direction only (run to goal to lead); every reverse lookup is derived by scanning.
With a store (--store or ORCHESTRATE_STORE), every transition writes <store>/checkpoints/<lead>/<generation>.json
and then, once it reads back intact, <store>/locators/<lead>.json, which says where the latest one is. A checkpoint
holds the lead's records, each of its runs' files and the decision ledger that decisions.workspace_path configures,
with its notes. export_branch adds the committed work of one branch as a Git bundle under <store>/branches/, and
restore brings it back without moving any branch. This file is the only writer of recovered run records.

For tests only: ORCHESTRATE_CRASH_AT=N ends the process just before its Nth durable replace or removal.
run.py imports this file; it imports nothing of run.py. Only the Python standard library is used.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import binding
import harness_facts

SCHEMA_VERSION = 2
RESERVED = ("leads", "goals", "journal", "migrations")
CARD_BYTES = 4096
PAGE_BYTES = 3000  # what one page of obligations may take, leaving room for the page's own fields
KEEP_CHECKPOINTS = 3
STORE_ENV = "ORCHESTRATE_STORE"
REQUIRED = ("plan.json", "state.json", "parent.json")  # a run's files without which a checkpoint is incomplete
RUN_FILES = REQUIRED + ("quality.json", "lifecycle.json", "decision-weights.json", "report-cursor.json",
                        "watchdog.paused")
RUN_DIRS = ("handoffs", "briefs")
TRANSIENT = ("watchdog.paused",)  # removed on purpose when the run resumes, so a later checkpoint may lack it
LEADS_WORD = "No reader sees the lead's conversation in run {run}, so {what} rest on the lead's word there."
MONITORING_PAUSED = ("watchdog.paused suspends automatic monitoring only. Read the owner's full instruction. "
                     "Use sync --watchdog only if continued monitoring is confirmed.")
CREDENTIAL = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{30,}|"
    rb"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bxox[abprs]-[A-Za-z0-9-]{10,}|\bsk-[A-Za-z0-9_-]{20,}|"
    rb"\bBearer\s+[A-Za-z0-9._~+/=-]{24,}|"
    rb"(?i:\b(?:api[_-]?key|secret|password|passwd|token)\b[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9+/_=-]{24,})"
)


class Refusal(Exception):
    report = None


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lead_id(handle):
    """The file-safe ID of the lead whose handle this is."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "-", handle).strip("-") or "lead"
    return safe if safe == handle else f"{safe[:80]}-{sha(handle.encode())[:16]}"


def encode(record):
    return (json.dumps(record, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# --------------------------------------------------------------------------
# Crash-safe files
# --------------------------------------------------------------------------

_steps = 0


def step():
    """Count one durable change; under ORCHESTRATE_CRASH_AT, end the process just before the chosen one."""
    global _steps
    _steps += 1
    at = os.environ.get("ORCHESTRATE_CRASH_AT")
    if at and at.isdigit() and _steps == int(at):
        os._exit(75)


def sync_dir(path):
    try:
        handle = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        pass
    finally:
        os.close(handle)


def valid(path, data):
    """Whether data is what a file at path should hold: JSON for a .json file, anything else otherwise."""
    if path.suffix != ".json":
        return True
    try:
        json.loads(data.decode("utf-8"))
        return True
    except (ValueError, UnicodeDecodeError):
        return False


def scratch(path):
    return path.with_name(f".{path.name}.{os.getpid()}.tmp")


def flushed(path, data):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def atomic_write(path, data, backup=True):
    """Replace path with data so a crash at any point leaves the old file or the new one, never part of either.
    The new bytes are written beside it, flushed and checked first. With backup, a live file that is itself
    valid is copied to <name>.bak (never moved away) before the replace."""
    path = Path(path)
    if not valid(path, data):
        raise Refusal(f"nothing was saved: the new {path.name} is not valid JSON; report this as a fault")
    path.parent.mkdir(parents=True, exist_ok=True)
    new = scratch(path)
    flushed(new, data)
    if backup and path.exists():
        live = path.read_bytes()
        if valid(path, live):  # a corrupt live file never overwrites the last good backup
            copy = scratch(path.with_name(path.name + ".bak"))
            flushed(copy, live)
            step()
            os.replace(copy, path.with_name(path.name + ".bak"))
    step()
    os.replace(new, path)
    sync_dir(path.parent)


def remove(path):
    step()
    Path(path).unlink(missing_ok=True)
    sync_dir(Path(path).parent)


def file_sha(path):
    try:
        return sha(Path(path).read_bytes())
    except FileNotFoundError:
        return None


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


@contextmanager
def locked(path):
    """One process at a time; a lock whose process has exited is cleared."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                pid = int(path.read_text().strip())
            except (OSError, ValueError):
                pid = None
            if pid is None or alive(pid):
                raise Refusal(f"another recorder command holds {path}; wait for it, or delete the file once the "
                              "process named inside it has exited")
            path.unlink(missing_ok=True)
    else:
        raise Refusal(f"another recorder command took {path} while this one cleared it; repeat this command")
    os.write(handle, str(os.getpid()).encode())
    os.close(handle)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def cleanup(folder):
    """Remove scratch files a process that has exited left in folder. Returns how many."""
    gone = 0
    for path in Path(folder).glob(".*.tmp"):
        pid = path.name.rsplit(".", 2)[-2]
        if pid.isdigit() and not alive(int(pid)):
            path.unlink(missing_ok=True)
            gone += 1
    return gone


# --------------------------------------------------------------------------
# Records
# --------------------------------------------------------------------------

def records_of(workspace):
    """The .orchestrate/ folder that holds a run workspace and its lead and goal records."""
    return Path(workspace).resolve().parent


def lead_path(records, lid):
    return Path(records) / "leads" / f"{lid}.json"


def goal_path(records, gid):
    return Path(records) / "goals" / f"{gid}.json"


def parent_path(workspace):
    return Path(workspace) / "parent.json"


def lineage(workspace):
    records = records_of(workspace)
    def required(path):
        value, fault = read_record(path)
        if not value:
            raise Refusal(f"recovery fault: {fault or path}; restore the record before continuing")
        return value
    link = required(parent_path(workspace))
    goal = required(goal_path(records, link["goal"]))
    return goal, required(lead_path(records, goal["lead"]))


def read_record(path):
    """(record, fault). Both None when the file does not exist."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as err:
        return None, f"{path} cannot be read ({err.__class__.__name__}: {err})"
    if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int or data["schemaVersion"] not in (1, 2):
        return None, f"{path} has an unsupported version; use the matching runtime and whole-generation recovery"
    if Path(path).parent.name == "goals" and "members" not in data:
        # Recorders before membership lists kept only the parent links. runs_of reports any it cannot read.
        links = Path(path).parent.parent.glob("*/parent.json")
        data["members"] = sorted(link.parent.name for link in links if link.parent.name not in RESERVED
                                 and (read_record(link)[0] or {}).get("goal") == Path(path).stem)
    return data, None


def require_binding(records, lead, meta=None):
    report = binding.inspect(Path(records).parent, lead)
    if report["mismatches"]:
        raise Refusal("; ".join(report["mismatches"]) + "; check recover.py binding and preview recover.py migrate")
    if meta and meta.get("policyRevision") != binding.policy_revision(meta):
        raise Refusal("effective policy revision does not match the frozen settings; use whole-generation recovery")


def new_lead(handle, store):
    return {"schemaVersion": SCHEMA_VERSION, "kind": "lead", "id": lead_id(handle), "handle": handle,
            "binding": binding.fingerprint(binding.SKILL),
            "lineage": os.urandom(16).hex(),
            "status": "active", "revision": 1, "ownershipRevision": 1, "createdAt": now(), "store": store,
            "epoch": {"number": 0, "startedAt": None}, "hosts": {}, "principals": [], "grants": [],
            "operations": [], "unmatchedWorkers": []}


def criteria_of(plan):
    texts = plan.get("acceptanceCriteria") if isinstance(plan, dict) else None
    criteria = [{"id": f"R{i}", "text": text, "source": "plan.json"}
                for i, text in enumerate(texts if isinstance(texts, list) else [], 1) if isinstance(text, str)]
    return criteria, sha(json.dumps(criteria, sort_keys=True).encode())[:16]


def new_goal(gid, lid, plan, imported, run, approval=None):
    criteria, digest = criteria_of(plan)
    outcome = plan.get("goal") if isinstance(plan, dict) else None
    return {"schemaVersion": 1, "kind": "goal", "id": gid, "lead": lid, "status": "open",
            "revision": 1, "createdAt": now(), "outcome": outcome if isinstance(outcome, str) else None,
            "criteria": criteria, "criteriaDigest": digest, "amendments": [], "decisions": [], "evidence": [],
            "imported": imported, "members": [run], **({"approval": approval} if approval else {})}


def run_dirs(records):
    """Every run workspace under records, in name order: a folder with a state.json that is not reserved."""
    try:
        found = sorted(path for path in Path(records).iterdir() if path.is_dir())
    except OSError:
        return []
    return [path for path in found if path.name not in RESERVED and (path / "state.json").exists()]


def collisions(records):
    """Reserved folders under records that hold a run's files instead of records."""
    return [name for name in RESERVED
            if any((Path(records) / name / own).exists() for own in ("plan.json", "state.json"))]


def goals_of(records, lid):
    """(goal records whose lead is lid, faults reading the others)."""
    goals, faults = [], []
    for path in sorted((Path(records) / "goals").glob("*.json")):
        record, fault = read_record(path)
        if fault:
            faults.append(fault)
        elif record.get("lead") == lid:
            goals.append(record)
    return goals, faults


def runs_of(records, goal_ids):
    """(run workspaces whose parent goal is one of goal_ids, faults reading their parent links)."""
    runs, faults = [], []
    expected = set()
    for gid in goal_ids:
        goal, fault = read_record(goal_path(records, gid))
        if not goal:
            faults.append(fault or f"missing goal {gid}")
        else:
            expected.update((gid, name) for name in goal.get("members", []))
    for path in sorted(set(run_dirs(records)) | {p.parent for p in Path(records).glob("*/parent.json")}):
        link, fault = read_record(parent_path(path))
        if fault:
            faults.append(fault)
        elif link and link.get("goal") in goal_ids:
            expected.discard((link["goal"], path.name))
            runs.append(path)
    for gid, name in sorted(expected):
        faults.append(f"{name}/parent.json no longer links to {gid}; restore the missing contributor")
    return runs, faults


def find_lead(records, handle):
    """(lead record, its path, fault) for handle: by its ID first, then by the handle each record names."""
    path = lead_path(records, lead_id(handle))
    record, fault = read_record(path)
    if record and record["handle"] != handle:
        return None, path, f"{handle} no longer owns this lead; the previous writer is fenced out"
    if record or fault:
        return record, path, fault
    for other in sorted((Path(records) / "leads").glob("*.json")):
        record, _ = read_record(other)
        if record and record.get("handle") == handle:
            return record, other, None
    return None, path, None


# --------------------------------------------------------------------------
# Writes that span records
# --------------------------------------------------------------------------

def journal_dir(records):
    return Path(records) / "journal"


def commit(records, label, writes):
    """Write several files as one operation. writes: (path, the sha256 it must hold now or None for absent,
    new bytes). The whole intent is saved first, so a crash leaves a pending operation that recover finishes.
    The caller holds the records lock."""
    root = Path(records).parent
    op_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}-{label}"
    op = {"schemaVersion": SCHEMA_VERSION, "id": op_id, "createdAt": now(), "label": label,
          "runtime": binding.fingerprint(binding.SKILL),
          "writes": [{"path": Path(path).resolve().relative_to(root.resolve()).as_posix(), "expect": expect,
                      "sha": sha(data), "data": base64.b64encode(data).decode()} for path, expect, data in writes]}
    path = journal_dir(records) / f"{op_id}.json"
    atomic_write(path, encode(op), backup=False)
    apply(records, path)
    return op_id


def apply(records, path):
    """Finish one pending operation. Repeating it changes nothing: a file that already holds its new bytes is
    skipped. A file that holds neither what the operation expected nor its new bytes is a conflict, and the
    operation stays pending for the lead to resolve."""
    op = json.loads(Path(path).read_text(encoding="utf-8"))
    if op.get("schemaVersion") not in (1, SCHEMA_VERSION) or (
            op["schemaVersion"] == SCHEMA_VERSION and op.get("runtime") != binding.fingerprint(binding.SKILL)):
        raise Refusal(f"pending operation {op['id']} requires its original runtime before recovery")
    root = Path(records).parent
    for write in op["writes"]:
        target = root / write["path"]
        current = file_sha(target)
        if current == write["sha"]:
            continue
        if current != write["expect"]:
            raise Refusal(f"pending operation {op['id']} conflicts at {target}: it holds neither what the operation "
                          f"expected nor what it would write. Compare the file with {path}, keep what is right, then "
                          "delete that journal file")
        atomic_write(target, base64.b64decode(write["data"]))
    remove(path)


def pending(records):
    return [path.stem for path in sorted(journal_dir(records).glob("*.json"))]


def require_consistent_history(records):
    marker = Path(records) / ".history-conflict"
    if marker.exists():
        raise Refusal(marker.read_text(encoding="utf-8"))
    if (Path(records) / "migrations" / "pending.json").exists():
        raise Refusal("migration pending; finish the whole generation with recover.py before writing")


def recover(records):
    """Finish every pending operation and clear scratch files of exited processes. Returns the finished IDs.
    The caller holds the records lock."""
    records = Path(records)
    require_consistent_history(records)
    for folder in [records / name for name in RESERVED] + run_dirs(records):
        cleanup(folder)
        for subdir in ("briefs", "handoffs"):
            cleanup(folder / subdir)
    done = []
    for path in sorted(journal_dir(records).glob("*.json")):
        apply(records, path)
        done.append(path.stem)
    return done


def records_lock(records):
    return locked(Path(records) / ".records.lock")


def generation_targets(files):
    """Only recorder-owned records have a fallback to reseed. The ledger has its own writer."""
    return {path for path in files if path.startswith(".orchestrate/") and len(Path(path).parts) == 3
            and (Path(path).parent.name in ("leads", "goals") or Path(path).name in
                 ("state.json", "parent.json", "lifecycle.json", "quality.json"))}


def check_fallback(target, live):
    backup = target.with_name(target.name + ".bak")
    if not backup.exists():
        return
    try:
        fallback = json.loads(backup.read_bytes())
        if target.name == "state.json":
            fallback, live = fallback["run"], live["run"]
        if fallback["schemaVersion"] != live["schemaVersion"] and not (
                target.parent.name == "goals" and fallback["schemaVersion"] == 1 and live["schemaVersion"] == 2):
            raise ValueError("incompatible schema")
        if target.parent.name == "leads" and fallback.get("binding") != live.get("binding"):
            raise ValueError("incompatible runtime")
    except (KeyError, TypeError, ValueError) as err:
        raise Refusal(f"{backup}: cannot verify backup ({err}); use whole-generation recovery") from err


def migration_intent(records, before, after, window, direction, comparison):
    if before.keys() != after.keys() or any(before[k] != after[k] for k in before.keys() - generation_targets(before)):
        raise Refusal("migration would change unrelated records or lose history")
    writes = []
    for name in sorted(generation_targets(before)):
        check_fallback(records.parent / name, json.loads(before[name]))
        data = after[name]
        if not valid(Path(name), data) or CREDENTIAL.search(data):
            raise Refusal(f"cannot checkpoint migrated {name}; correct it before cutover")
        for target in (name, name + ".bak"):
            path = records.parent / target
            if path.resolve() != path:
                raise Refusal(f"migration cannot follow a symbolic link at {path}")
            expected = sha(before[name]) if target == name else file_sha(path)
            writes.append({"path": target, "expect": expected, "sha": sha(data), "data": base64.b64encode(data).decode()})
    return {"direction": direction, "window": window, "writes": writes, "comparison": comparison,
            "from": content_digest(before), "to": content_digest(after), "runtime": binding.fingerprint(binding.SKILL)}


def checked_files(locator):
    point, fault = verified_checkpoint(locator)
    if fault:
        raise Refusal(f"whole-generation recovery required: {fault}")
    files = {e["path"]: base64.b64decode(e["data"]) for e in point["files"]}
    if content_digest(files) != locator["content"]:
        raise Refusal("checkpoint contents do not match the verified generation")
    return files


def apply_generation(records, intent, verify):
    """Run under the records and run locks. Never expose an intent to legacy journal globbing."""
    window = intent["window"]
    prior = window["before"]
    lid = prior["lead"]
    store = window["store"]
    path = records / "migrations/pending.json"
    fence = records / ".history-conflict"  # understood even by the schema 7 writer
    body = encode(intent)
    header = {"direction": intent["direction"], "lead": lid, "from": intent["from"], "to": intent["to"],
              "intent": sha(body), "runtime": intent["runtime"], "previous": window["previous"],
              "previousBinding": window["previousBinding"]}
    marker = b"migration pending; repeat recover.py with the same cutover arguments\n" + encode(header)
    if binding.fingerprint(binding.SKILL) != intent["runtime"] or pending(records):
        raise Refusal("runtime changed or ordinary journal pending; reconcile before finishing migration")
    if binding.fingerprint(window["previous"]) != window["previousBinding"]:
        raise Refusal("the matching previous runtime is unavailable; restore its verified installation")
    checked_files(prior)
    locators = {lid, lead_id(prior["handle"])}
    for key in locators:
        locator, fault = read_locator(store, key)
        if fault or not locator or content_digest(checked_files(locator)) not in (intent["from"], intent["to"]):
            raise Refusal(fault or f"migration conflicts with missing or changed checkpoint history for {key}")
    pin = rollback_path(store, lid)
    if pin.exists() and pin.read_bytes() != encode(window):
        raise Refusal("rollback window conflicts with the pinned generation")
    if not fence.exists():
        atomic_write(fence, marker, backup=False)
    if fence.read_bytes() != marker:
        raise Refusal("migration conflicts with the writer fence; compare the original records and runtime")
    if not path.exists():
        atomic_write(path, body, backup=False)
    if path.read_bytes() != body:
        raise Refusal("migration intent conflicts with the verified generation")
    files = files_of(records, lid)
    targets = generation_targets(files)
    projected = files.copy()
    todo = []
    for write in intent["writes"]:
        name = write["path"]
        target = records.parent / name
        data = base64.b64decode(write["data"])
        if target.resolve() != target or name.removesuffix(".bak") not in targets or sha(data) != write["sha"]:
            raise Refusal(f"unsafe or damaged migration intent for {name}")
        if name in targets:
            projected[name] = data
        current = file_sha(target)
        if current == write["sha"]:
            continue
        if current != write["expect"]:
            raise Refusal(f"migration conflicts at {target}; reconcile the whole generation before retrying")
        todo.append((target, data))
    if content_digest(projected) != intent["to"]:
        raise Refusal("migration conflicts with changed plan, membership, history or ledger")
    for target, data in todo:
        atomic_write(target, data, backup=False)
    actual = files_of(records, lid)
    if content_digest(actual) != intent["to"]:
        raise Refusal("migration failed whole-generation verification; keep old writers stopped")
    for name in generation_targets(actual):
        if file_sha(records.parent / (name + ".bak")) != sha(actual[name]):
            raise Refusal(f"migration failed backup verification for {name}; keep old writers stopped")
    comparison = verify(intent["comparison"])
    if intent["direction"] == "migrate":
        if not pin.exists():
            atomic_write(pin, encode(window), backup=False)
        if pin.read_bytes() != encode(window):
            raise Refusal("rollback window conflicts with the pinned generation")
    locator = checkpoint(records, lid, migrating=True)
    if checked_files(locator) != actual or any(read_locator(store, key) != (locator, None) for key in locators):
        raise Refusal("migration checkpoint does not match the complete live generation")
    if intent["direction"] == "rollback" and pin.exists():
        remove(pin)
    remove(path)
    remove(fence)
    return {"generation": locator["generation"], "comparison": comparison}


# --------------------------------------------------------------------------
# Durable checkpoint and locator
# --------------------------------------------------------------------------

def store_dir(store):
    return Path(store).expanduser().resolve() if store else None


def locator_path(store, lid):
    return store_dir(store) / "locators" / f"{lid}.json"


def checkpoint_path(store, lid, generation):
    return store_dir(store) / "checkpoints" / lid / f"{generation:08d}.json"


def ledger_files(root):
    """The configured ledger relative to the run root, and the files to checkpoint alongside it."""
    root = Path(root).resolve()
    import decisions
    try:
        ledger = decisions.workspace_path(root)
    except decisions.Refusal as err:
        raise Refusal(f"recovery fault: the decision ledger cannot be found ({err}); a checkpoint without it "
                      "would be incomplete") from err
    notes = ledger.with_name(ledger.stem)
    found = [ledger] if ledger.is_file() else []
    found += sorted(path for path in notes.rglob("*") if path.is_file() or path.is_symlink()) if notes.is_dir() else []
    for path in found:
        if path.is_symlink():
            raise Refusal(f"recovery fault: {path} is a symbolic link; a checkpoint copies only regular files")
    return ledger.relative_to(root).as_posix(), found


def ledger_part(root, ledger, name):
    """Whether name, relative to root like ledger, is a file the ledger needs: its own or, at version 8, a record."""
    import decisions
    return name == ledger or bool(Path(name).parent == Path(ledger).with_suffix("")
                                  and decisions.RECORD_NAME.match(Path(name).name) and decisions.in_records(Path(root) / ledger))


def files_of(records, lid):
    """{path relative to the root: bytes} of everything this lead's role needs back after losing the workspace:
    its lead record, its goals, each of their runs' files and the configured decision ledger with its notes.
    Refuses rather than leave out a goal or run it cannot read, a run file it requires or a file it cannot read."""
    records = Path(records).resolve()
    root = records.parent
    found = {lead_path(records, lid)}
    goals, faults = goals_of(records, lid)
    found |= {goal_path(records, goal["id"]) for goal in goals}
    runs, broken = runs_of(records, {goal["id"] for goal in goals})
    if faults or broken:
        raise Refusal(f"recovery fault: {(faults + broken)[0]}; a checkpoint without it would be incomplete")
    for run in runs:
        gone = [name for name in REQUIRED if not (run / name).is_file()]
        if gone:
            raise Refusal(f"recovery fault: {run / gone[0]} is missing; restore it before advancing the checkpoint")
        found |= {run / name for name in RUN_FILES if (run / name).is_file()}
        for folder in RUN_DIRS:
            found |= {path for path in (run / folder).rglob("*") if path.is_file()}
    found |= set(ledger_files(root)[1])
    out = {}
    for path in sorted(found):
        try:
            if path.resolve() != path:
                raise Refusal(f"recovery fault: a checkpoint cannot follow a symbolic link at {path}")
            out[path.relative_to(root).as_posix()] = path.read_bytes()
        except OSError as err:
            raise Refusal(f"recovery fault: {path} cannot be read ({err}); a checkpoint without it would be "
                          "incomplete") from err
    return out


def content_digest(files):
    return sha(json.dumps({path: sha(data) for path, data in sorted(files.items())}).encode())


def read_locator(store, lid):
    if not store:
        return None, None
    return read_record(locator_path(store, lid))


def verified_checkpoint(locator):
    """(checkpoint, fault): the checkpoint a locator names, once its digest and every file in it match."""
    try:
        data = Path(locator["checkpoint"]).read_bytes()
    except OSError as err:
        return None, f"checkpoint {locator['checkpoint']} cannot be read ({err})"
    if sha(data) != locator["digest"]:
        return None, f"checkpoint {locator['checkpoint']} does not match the digest its locator holds"
    point = json.loads(data.decode("utf-8"))
    if point.get("schemaVersion") != locator["schemaVersion"] or point["schemaVersion"] not in (1, SCHEMA_VERSION):
        return None, "unsupported checkpoint version; use the matching runtime and whole-generation recovery"
    for entry in point["files"]:
        if sha(base64.b64decode(entry["data"])) != entry["sha"]:
            return None, f"checkpoint {locator['checkpoint']} holds a damaged copy of {entry['path']}"
    paths = {entry["path"] for entry in point["files"]}
    wanted = {f"{path.rsplit('/', 1)[0]}/{name}" for path in paths if path.endswith("/parent.json") for name in REQUIRED}
    if not any(path.endswith(f"leads/{point['lead']}.json") for path in paths):
        wanted.add(f"leads/{point['lead']}.json")
    if wanted - paths:
        return None, f"checkpoint {locator['checkpoint']} is incomplete: it lacks {sorted(wanted - paths)[0]}"
    return point, None


def rollback_path(store, lid):
    return store_dir(store) / "migrations" / f"{lid}.rollback"


def checkpoint(records, lid, *, migrating=False, rotate=False):
    """Checkpoint this lead's records to its store and advance the locator once the copy reads back intact.
    Returns the locator, or None for a lead without a store. Nothing new is written when the latest verified
    checkpoint already holds these files."""
    if not migrating:
        require_consistent_history(records)
    lead, fault = read_record(lead_path(records, lid))
    if fault:
        raise Refusal(f"recovery fault: {fault}; nothing was checkpointed")
    if not lead or not lead.get("store"):
        return None
    if not migrating:
        require_binding(records, lead)
    store = lead["store"]
    waiting = pending(records)
    if waiting:
        raise Refusal(f"recovery fault: operation {waiting[0]} is still pending, so the records hold part of it; "
                      "run resume, which finishes it or names its conflict, before checkpointing")
    files = files_of(records, lid)
    if not migrating:
        check_members(records, lead)
    content = content_digest(files)
    ledger = ledger_files(Path(records).resolve().parent)[0]
    with locked(store_dir(store) / "locators" / f".{lid}.lock"):
        locator, fault = read_locator(store, lid)
        if fault:
            raise Refusal(f"recovery fault: {fault}")
        if not locator and any((store_dir(store) / "checkpoints" / lid).glob("*.json")) and migrating:
            raise Refusal("missing locator for existing history; recover the original checkpoint before cutover")
        if locator:
            previous, fault = verified_checkpoint(locator)
            if fault:
                raise Refusal(f"recovery fault: {fault}")
            check_lineage(previous, Path(records).parent)
            # A run's record or the same ledger going missing is damage; a removed pause marker, a note, or the
            # ledger of a name the settings no longer configure is not.
            missing = {e["path"] for e in previous["files"]
                       if ledger == previous.get("ledger") and ledger_part(Path(records).parent, ledger, e["path"])
                       or e["path"].startswith(f"{Path(records).resolve().name}/")
                       and Path(e["path"]).name not in TRANSIENT} - files.keys()
            if missing:
                raise Refusal(f"recovery fault: restore {sorted(missing)[0]} before advancing the checkpoint")
        for name, data in files.items():
            if CREDENTIAL.search(data):
                raise Refusal(f"recovery fault: {name} looks like it contains a credential; remove it before saving")
            if not valid(Path(name), data):
                raise Refusal(f"recovery fault: repair {name} before advancing the checkpoint")
        window = rollback_path(store, lid)
        pinned = None
        if window.exists():
            rollback = json.loads(window.read_bytes())
            if not migrating and rollback["after"] != content:
                remove(window)
            else:
                pinned = rollback["before"]["generation"]
        alias = lead_id(lead["handle"])
        if not rotate and locator and locator.get("content") == content:
            # A crash can land between publishing the primary locator and the current writer's alias.
            if migrating and alias != lid and read_locator(store, alias) != (locator, None):
                atomic_write(locator_path(store, alias), encode(locator), backup=False)
            return locator
        made = [int(path.stem) for path in (store_dir(store) / "checkpoints" / lid).glob("*.json")
                if path.stem.isdigit()]
        generation = max([locator["generation"] if locator else 0] + made) + 1
        root = str(Path(records).parent.resolve())
        point = {"schemaVersion": lead["schemaVersion"], "lead": lid, "handle": lead["handle"], "generation": generation,
                 "createdAt": now(), "root": root, "content": content, "ledger": ledger,
                 "files": [{"path": path, "sha": sha(data), "data": base64.b64encode(data).decode()}
                           for path, data in files.items()]}
        data = encode(point)
        target = checkpoint_path(store, lid, generation)
        atomic_write(target, data, backup=False)
        candidate = {"schemaVersion": lead["schemaVersion"], "lead": lid, "handle": lead["handle"], "root": root,
                     "generation": generation, "checkpoint": str(target), "digest": sha(data), "content": content,
                     "verifiedAt": now()}
        if verified_checkpoint(candidate)[1]:
            raise Refusal(f"checkpoint {target} did not read back intact; the locator still names generation "
                          f"{locator['generation'] if locator else 'none'}")
        atomic_write(locator_path(store, lid), encode(candidate), backup=False)
        if lid != alias:
            atomic_write(locator_path(store, alias), encode(candidate), backup=False)
        for old in sorted(set(made) | {generation})[:-KEEP_CHECKPOINTS]:
            if old != pinned:
                remove(checkpoint_path(store, lid, old))
        return candidate


def health(records, lead):
    """What the lead and the owner need to know of recovery at a yield."""
    store = lead.get("store")
    if not store:
        return {"class": "local-only", "generation": None, "verifiedAt": None, "expiry": None, "current": None,
                "note": "no durable store: losing this workspace loses the role. Hold any effect whose intent "
                        "could not be recovered, or set a store (references/recovery.md)"}
    locator, fault = read_locator(store, lead["id"])
    if locator:
        _, fault = verified_checkpoint(locator)
    try:
        live = content_digest(files_of(records, lead["id"]))
    except Refusal as err:
        live, fault = None, fault or str(err)
    current = bool(locator) and not fault and locator.get("content") == live
    return {"class": "durable", "store": str(store_dir(store)), "generation": locator and locator["generation"],
            "verifiedAt": locator and locator["verifiedAt"], "expiry": "unknown", "current": current,
            "fault": fault or (None if locator else "no checkpoint has been verified yet")}


_changed = {}  # the run folders this command has written, in order; releasing the run lock finishes each once


def changed(workspace):
    """Every save of a run's records calls this. The run lock's release then writes the generated files and the
    checkpoint, once however many saves the command made."""
    _changed[Path(workspace)] = True


def take_changed():
    found = list(_changed)
    _changed.clear()
    return found


def saved(workspace):
    """After a run's state changed: checkpoint the lead it belongs to. Never fails the save that called it;
    a checkpoint that could not be made shows as not current in next and resume."""
    try:
        records = records_of(workspace)
        link, _ = read_record(parent_path(workspace))
        goal, _ = read_record(goal_path(records, link["goal"])) if link else (None, None)
        if goal:
            checkpoint(records, goal["lead"])
    except Exception:
        pass


def run_health(workspace):
    """Storage health for the lead a run belongs to, for next. None for a run with no parent link."""
    records = records_of(workspace)
    link, _ = read_record(parent_path(workspace))
    goal, _ = read_record(goal_path(records, link["goal"])) if link else (None, None)
    lead, fault = read_record(lead_path(records, goal["lead"])) if goal else (None, None)
    if fault:
        return {"class": "unknown", "fault": fault}
    return health(records, lead) if lead else None


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def known_run(store, lid, workspace):
    """Whether the lead's latest verified checkpoint holds this run's state.json."""
    locator, _ = read_locator(store, lid)
    point = verified_checkpoint(locator)[0] if locator else None
    if not point:
        return False
    try:
        rel = Path(workspace).resolve().relative_to(Path(point["root"])).as_posix()
    except ValueError:
        return False
    return any(entry["path"] == f"{rel}/state.json" for entry in point["files"])


def init_run(workspace, state_bytes, plan, writer, goal=None, store=None, approve=None):
    """Create a run's state.json together with its parent link, and the lead and goal records it needs, as one
    operation. approve returns the owner's approval of a new goal, or refuses. Returns (lead ID, goal ID, approval)."""
    workspace = Path(workspace)
    records = records_of(workspace)
    if workspace.resolve().name in RESERVED:
        raise Refusal(f"{workspace} is named {workspace.resolve().name}, which .orchestrate/ keeps for lead, goal "
                      f"and journal records; use another rootSlug folder")
    store = store or os.environ.get(STORE_ENV) or None
    with records_lock(records):
        recover(records)
        if (workspace / "state.json").exists():
            raise Refusal("state.json already exists; this workspace holds a run. Use sync after editing plan.json")
        lead, path, fault = find_lead(records, writer)
        if fault:
            raise Refusal(f"recovery fault: {fault}. A missing or damaged record never starts a new lead: run "
                          "resume, which says how to restore it")
        require_binding(records, lead)
        lid = lead["id"] if lead else lead_id(writer)
        if (lead or {}).get("status") == "released":
            raise Refusal(f"lead {lid} was released; a new run needs the owner to give the role back first")
        known_store = (lead or {}).get("store") or store
        if known_store and known_run(known_store, lid, workspace):
            raise Refusal(f"the latest checkpoint of lead {lid} holds a run at {workspace} whose state.json is gone; "
                          "missing files never start a run over. Restore it with restore, then run next")
        if not lead and read_locator(known_store, lid) != (None, None):
            raise Refusal("recovery fault: a durable locator already exists; restore this lead before initialization")
        approval = approve() if approve and not goal else None
        writes = []
        if lead is None:
            writes.append((path, None, encode(new_lead(writer, store))))
        if goal:
            record, fault = read_record(goal_path(records, goal))
            if fault or not record or record.get("lead") != lid:
                raise Refusal(fault or f"goal {goal} is not one of lead {lid}'s goals; leave out --goal for a new one")
            if record["status"] != "open" or record["criteriaDigest"] != criteria_of(plan)[1]:
                raise Refusal("continuation needs an open goal and its original criteria")
            gid = goal
            existing, faults = runs_of(records, {gid})
            if faults:
                raise Refusal("; ".join(faults))
            record["members"] = sorted({run.name for run in existing} | {workspace.name})
            record["revision"] += 1
            target = goal_path(records, gid)
            writes.append((target, sha(target.read_bytes()), encode(record)))
            frozen_with = record.get("approval")
        else:
            frozen_with = approval
            gid = f"{workspace.resolve().name}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}"
            writes.append((goal_path(records, gid), None, encode(new_goal(gid, lid, plan, False, workspace.name, approval))))
        writes.append((parent_path(workspace), None, encode({"schemaVersion": 1, "goal": gid})))
        if any(task.get("seat") for task in plan["tasks"]):
            import lifecycle
            import quality
            frozen, _ = quality.freeze(None, plan, frozen_with)
            writes.append((workspace / quality.RECORD, None, encode(frozen)))
            writes.append((workspace / lifecycle.SIDECAR, None, encode(lifecycle.empty())))
        writes.append((workspace / "state.json", None, state_bytes))
        commit(records, "init", writes)
    checkpoint(records, lid)
    return lid, gid, approval


def import_runs(root, handle=None):
    """Give every run under root that has no parent link one, with a lead and an imported goal, without moving
    or changing its files. Importing again changes nothing."""
    records = Path(root) / ".orchestrate"
    clash = collisions(records)
    if clash:
        raise Refusal(f"{', '.join(str(records / name) for name in clash)} hold(s) a run's files, but .orchestrate/ "
                      "keeps these names for lead, goal and journal records. Move that run to a folder of another "
                      "name by hand, then import again; nothing was imported")
    imported, skipped, faults, leads = [], [], [], set()
    with records_lock(records):
        recover(records)
        for run in run_dirs(records):
            if parent_path(run).exists():
                skipped.append(run.name)
                continue
            try:
                state = json.loads((run / "state.json").read_text(encoding="utf-8"))
                writer = state["run"]["writer"]
            except (OSError, ValueError, KeyError, TypeError) as err:
                faults.append(f"{run / 'state.json'} cannot be read ({err}); it was not imported")
                continue
            if handle is not None and writer != handle:
                continue
            try:
                plan = json.loads((run / "plan.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                plan = {}
            lead, path, fault = find_lead(records, writer)
            if fault:
                faults.append(f"recovery fault: {fault}; {run.name} was not imported")
                continue
            require_binding(records, lead)
            lid = lead["id"] if lead else lead_id(writer)
            gid = f"imported-{run.name}"
            writes = [] if lead else [(path, None, encode(new_lead(writer, os.environ.get(STORE_ENV) or None)))]
            if not goal_path(records, gid).exists():
                writes.append((goal_path(records, gid), None, encode(new_goal(gid, lid, plan, True, run.name))))
            writes.append((parent_path(run), None, encode({"schemaVersion": 1, "goal": gid})))
            commit(records, "import", writes)
            imported.append(run.name)
            leads.add(lid)
    for lid in sorted(leads):
        checkpoint(records, lid)
    return {"ok": not faults, "imported": imported, "alreadyLinked": skipped, "faults": faults}


def check_lineage(point, root):
    """A valid file from an accidentally reinitialized workspace is not a newer revision."""
    for entry in point["files"]:
        path = root / entry["path"]
        if path.name not in ("parent.json", "state.json") and path.parent.name != "leads":
            continue
        if not path.resolve().is_relative_to(root.resolve()):
            raise Refusal("checkpoint path leaves the authorized root")
        if not path.exists():
            continue
        data = path.read_bytes()
        if not valid(path, data):
            continue
        live, saved = json.loads(data), json.loads(base64.b64decode(entry["data"]))
        if path.parent.name == "leads":
            same = live.get("lineage", live.get("createdAt")) == saved.get("lineage", saved.get("createdAt"))
        elif path.name == "parent.json":
            same = live.get("goal") == saved.get("goal")
        else:
            same = live.get("run", {}).get("startedAt") == saved.get("run", {}).get("startedAt")
        if not same:
            message = (f"recovery fault: {path} belongs to a different history; restore to an empty root "
                       "and reconcile the two histories before continuing")
            atomic_write(root / ".orchestrate" / ".history-conflict", message.encode(), backup=False)
            raise Refusal(message)


def restorable(root, handle, store=None):
    """Everything restore checks before it writes, and nothing it writes: (store, locator, checkpoint, root,
    branch record or None). Refuses a checkpoint that fails its digest or lacks a run's records, one whose ledger
    the repository's decisions settings no longer name, and a branch bundle that does not apply to root."""
    lid = lead_id(handle)
    store = store or os.environ.get(STORE_ENV)
    if not store:
        raise Refusal(f"no store to restore from: pass --store or set {STORE_ENV} to the folder lead {lid} "
                      "checkpointed to")
    locator, fault = read_locator(store, lid)
    if fault or not locator:
        raise Refusal(fault or f"{locator_path(store, lid)} does not exist; this store has no checkpoint of lead {lid}")
    point, fault = verified_checkpoint(locator)
    if fault:
        raise Refusal(f"recovery fault: {fault}; nothing was restored")
    if point["handle"] != handle:
        raise Refusal("this checkpoint belongs to another writer; the previous writer is fenced out")
    root = Path(root) if root else Path(point["root"])
    saved_ledger = point.get("ledger")
    if saved_ledger and any(entry["path"] == saved_ledger for entry in point["files"]):
        here = ledger_files(root)[0]
        if here != saved_ledger:
            raise Refusal(f"the checkpoint holds the decision ledger {saved_ledger}, but this repository's decisions "
                          f"settings name {here}; restore the repository's decisions settings first, then restore "
                          "again. Nothing was restored")
    check_restore_versions(root, point)
    return store, locator, point, root, ready_branch(root, store, lid)


def check_restore_versions(root, point):
    records = root / ".orchestrate"
    require_consistent_history(records)
    files = {entry["path"]: base64.b64decode(entry["data"]) for entry in point["files"]}
    for name in generation_targets(files):
        target = root / name
        saved = json.loads(files[name])
        check_fallback(target, saved)
        if target.parent.name == "leads":
            require_binding(records, saved)
        elif target.name == "state.json":
            if saved["run"]["schemaVersion"] != binding.fingerprint(binding.SKILL)["schemas"]["run"]:
                raise Refusal(f"{target}: unsupported checkpoint version; use whole-generation recovery")
            require_binding(records, None, saved["run"])
        if not target.exists() or not valid(target, target.read_bytes()):
            continue
        live = json.loads(target.read_bytes())
        if target.parent.name == "leads":
            require_binding(records, live)
        if target.name == "state.json":
            live, saved = live["run"], saved["run"]
        if live.get("schemaVersion") != saved.get("schemaVersion"):
            raise Refusal(f"{target} belongs to an incompatible generation; use whole-generation recovery")


def restore(root, handle, store=None):
    """Put back, from the lead's latest verified checkpoint, every file that is missing or damaged, then the
    branch its store holds a bundle of. A file that is valid but differs is newer than the checkpoint and is kept;
    a branch name that holds other work is left where it is. Repeating it changes nothing."""
    store, locator, point, root, branch = restorable(root, handle, store)
    records = root / ".orchestrate"
    restored, unchanged, kept = [], [], []
    with records_lock(records):
        check_restore_versions(root, point)
        check_lineage(point, root)
        for entry in point["files"]:
            target, data = root / entry["path"], base64.b64decode(entry["data"])
            if not target.resolve().is_relative_to(root.resolve()):
                raise Refusal("checkpoint path leaves the authorized root")
            try:
                live = target.read_bytes()
            except FileNotFoundError:
                live = None
            if live is not None and sha(live) == entry["sha"]:
                unchanged.append(entry["path"])
            elif live is not None and valid(target, live):
                kept.append(entry["path"])
            else:
                if live is not None:  # keep the damaged copy as evidence
                    atomic_write(target.with_name(target.name + ".damaged"), live, backup=False)
                atomic_write(target, data, backup=False)
                if file_sha(target) != entry["sha"]:
                    raise Refusal(f"{target} did not read back as restored; check the disk, then restore again")
                restored.append(entry["path"])
        recover(records)
    return {"ok": True, "lead": point["lead"], "generation": locator["generation"], "root": str(root),
            "restored": restored, "unchanged": len(unchanged), "keptNewer": kept,
            "branch": branch and fetch_branch(root, branch)}


# --------------------------------------------------------------------------
# Committed work: one branch as a Git bundle in the store
# --------------------------------------------------------------------------

def git(cwd, *args):
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if done.returncode:
        lines = (done.stderr or done.stdout).strip().splitlines()
        raise Refusal(f"git {args[0]} failed in {cwd}: {lines[-1] if lines else 'no output'}")
    return done.stdout.rstrip("\n")


def branch_record_path(store, lid):
    return store_dir(store) / "branches" / f"{lid}.json"


def export_branch(records, lid, branch, base):
    """Bundle the commits of base..branch into the lead's store and name the bundle in
    <store>/branches/<lead>.json once it verifies; the record before keeps naming the bundle before until then.
    Only committed work travels, and nothing under the root changes."""
    lead, fault = read_record(lead_path(records, lid))
    if fault or not lead:
        raise Refusal(f"recovery fault: {fault or f'lead {lid} has no record'}; nothing was bundled")
    if not lead.get("store"):
        raise Refusal(f"lead {lid} has no store; set {STORE_ENV} or run resume with --store, then bundle again")
    root = Path(records).resolve().parent
    name = branch.removeprefix("refs/heads/")
    tip = git(root, "rev-parse", "--verify", f"refs/heads/{name}^{{commit}}")
    start = git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    if not git(root, "rev-list", f"{start}..{tip}"):
        raise Refusal(f"{name} holds no commit beyond {base}; there is no committed work to bundle")
    folder = store_dir(lead["store"]) / "branches"
    with locked(folder / f".{lid}.lock"):
        bundle = folder / f"{lid}-{tip[:12]}.bundle"
        new = scratch(bundle)
        try:
            git(root, "bundle", "create", str(new), f"refs/heads/{name}", f"^{start}")
            git(root, "bundle", "verify", str(new))
            step()
            os.replace(new, bundle)
        finally:
            new.unlink(missing_ok=True)
        sync_dir(folder)
        record = {"schemaVersion": SCHEMA_VERSION, "lead": lid, "branch": name, "commit": tip, "base": start,
                  "bundle": bundle.name, "sha": file_sha(bundle), "createdAt": now()}
        previous, _ = read_record(branch_record_path(lead["store"], lid))
        atomic_write(branch_record_path(lead["store"], lid), encode(record), backup=False)
        if previous and previous.get("bundle") not in (None, bundle.name) and "/" not in previous["bundle"]:
            remove(folder / previous["bundle"])
    return record


def ready_branch(root, store, lid):
    """The branch record of the lead's store once its bundle matches its digest and applies to root; None when
    the store holds no bundle. Writes nothing."""
    record, fault = read_record(branch_record_path(store, lid))
    if fault:
        raise Refusal(f"recovery fault: {fault}; nothing was restored")
    if not record:
        return None
    bundle = branch_record_path(store, lid).parent / safe_name(record["bundle"])
    if file_sha(bundle) != record["sha"]:
        raise Refusal(f"recovery fault: {bundle} is missing or does not match the digest {branch_record_path(store, lid)} "
                      "holds; nothing was restored")
    try:
        top = git(root, "rev-parse", "--show-toplevel")
        git(top, "bundle", "verify", str(bundle))
    except Refusal as err:
        raise Refusal(f"the bundle of {record['branch']} does not apply here ({err}). Restore in a Git checkout that "
                      f"holds {record['base']}, such as a fresh clone; nothing was restored") from err
    return {**record, "path": str(bundle), "top": top}


def safe_name(name):
    if not isinstance(name, str) or not name or "/" in name or name.startswith("."):
        raise Refusal(f"the branch record names {name!r}, which is not a file in its folder; do not use this store")
    return name


def fetch_branch(root, record):
    """Put the bundled branch back under its own name, or under recovered/<name>-<commit> when that name holds
    other work. Never moves an existing branch."""
    name, tip, top = record["branch"], record["commit"], record["top"]
    target, n = name, 0
    while True:
        try:
            have = git(top, "rev-parse", "--verify", "--quiet", f"refs/heads/{target}^{{commit}}")
        except Refusal:
            have = None
        if have in (None, tip):
            break
        n += 1
        target = f"recovered/{name}-{tip[:7]}" + (f"-{n - 1}" if n > 1 else "")
    if have is None:
        git(top, "fetch", "--quiet", record["path"], f"refs/heads/{name}:refs/heads/{target}")
    return {"name": target, "commit": tip, "created": have is None, "renamed": target != name}


# --------------------------------------------------------------------------
# Resume: pointer and card
# --------------------------------------------------------------------------

def obligations(lead, runs):
    """Every open obligation of the lead in a stable order: (kind, reference) pairs."""
    items = [("uncertain-effect", str(op.get("id", op)) if isinstance(op, dict) else str(op))
             for op in lead.get("operations", [])]
    items += [("unmatched-worker", str(w.get("handle", w)) if isinstance(w, dict) else str(w))
              for w in lead.get("unmatchedWorkers", [])]
    for slug, out in runs:
        if out is None:
            items.append(("unchecked-run", slug))
            continue
        items += [("attempt-running", f"{slug}/{r['task']}") for r in out["running"]]
        items += [("launch-uncertain", f"{slug}/{r['task']}") for r in out["reserved"]]
        items += [("stalled", f"{slug}/{r['task']}") for r in out["stalled"]]
        items += [("resend-handoff", f"{slug}/{r['task']}") for r in out.get("awaitingResend", [])]
        for action in out["actions"]:
            kind = action["type"]
            if kind in ("freeze", "restore-checks", "add-checks"):
                items += [(kind, f"{slug}/{name}") for name in action["scopes"]]
            elif kind in ("observe", "ledger-fault", "quality-fault", "queue-fault", "member-fault", "publication",
                          "review-decisions", "plan"):
                items.append((kind, slug))
            elif kind in ("diagnose", "reconcile", "retained-capacity", "locate", "plan-fix", "follow-up", "integrate", "reuse",
                          "finding", "legacy-review", "directive", "intake", "stale-citation"):
                items.append((kind, f"{slug}/{action['subject']}"))
            elif kind in ("report", "launch") and "lifecycle" in out:
                items.append((kind, f"{slug}/{action['subject']}"))
        for gate in out["gates"]:
            if gate["kind"] in ("pause", "budget", "capacity", "external", "recorder-fault"):
                ref = gate.get("id") or gate.get("subject")
                items.append((gate["kind"], f"{slug}/{ref}" if ref else slug))
        queue = out.get("decisionQueue", {})
        if not out.get("withdrawn") and out.get("delivery") != "cancelled" and not out.get("pause"):
            items += [("approval", f"{slug}/{name}") for name in out["awaitingDecision"]]
            items += [("evidence", f"{slug}/{key}") for key in out.get("quality", {}).get("gaps", {})]
            items += [("follow-up", f"{slug}/{item['id']}") for item in out.get("obligations", {}).get("followUps", [])
                      if item["gatesGoal"]]
            items += [("exhausted", f"{slug}/{item['task']}") for item in out["exhausted"]]
            waiting = queue.get("open", []) + queue.get("disclose", [])
            waiting += [item["id"] for item in queue.get("toConfirm", [])]
            items += [("decision", f"{slug}/{ident}") for ident in waiting]
        items += [("close-worker", f"{slug}/{item['agentId']}") for item in out["toClose"]]
        items += [("uncertain-effect", f"{slug}/{key}") for key in out.get("pendingEffects", [])]
        items += [("unmatched-worker", f"{slug}/{key}") for key in out.get("unmatchedWorkers", [])]
        items += [("approval", f"{slug}/{key}") for key in out.get("closureApprovals", [])]
    return sorted(set(items))


def pages_of(items):
    """Split items into pages of at most PAGE_BYTES of JSON each, in order."""
    pages, page, size = [], [], 2
    for kind, ref in items:
        item = [kind, ref]
        cost = len(json.dumps(item, ensure_ascii=False).encode()) + 1
        if page and size + cost > PAGE_BYTES:
            pages.append(page)
            page, size = [], 2
        page.append(item)
        size += cost
    return pages + [page] if page else pages


def fits(card):
    return len(json.dumps(card, ensure_ascii=False).encode("utf-8")) <= CARD_BYTES


def check_members(records, lead):
    goals, faults = goals_of(records, lead["id"])
    runs, broken = runs_of(records, {g["id"] for g in goals})
    if faults or broken:
        raise Refusal((faults + broken)[0])
    for workspace in runs:
        path = workspace / "state.json"
        try:
            meta = json.loads(path.read_bytes())["run"]
            version = meta["schemaVersion"]
            if type(version) is not int or version not in (*range(1, 7), lead["binding"]["schemas"]["run"]):
                raise Refusal(f"{path}: incompatible schema {version}; use whole-generation recovery")
            if version >= 8 and meta.get("policyRevision") != binding.policy_revision(meta):
                raise Refusal(f"{path}: effective policy revision mismatch; check recover.py binding")
            for name in ("quality", "lifecycle"):
                sidecar = workspace / f"{name}.json"
                if not sidecar.exists() and sidecar.with_suffix(".json.bak").exists():
                    raise Refusal(f"{sidecar} is missing; recover the whole generation before continuing")
                if sidecar.exists() and json.loads(sidecar.read_bytes())["schemaVersion"] != lead["binding"]["schemas"][name]:
                    raise Refusal(f"{sidecar}: unsupported version; use whole-generation recovery")
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise Refusal(f"recovery fault: {path} or a sidecar cannot be read ({err})") from err


def resume(root, handle, overview, cli, skill_text, store=None, hook=None, page=None,
           hook_protocol=None, hook_skill=None):
    """The resume card for the lead with this handle, at most CARD_BYTES. Finishes pending operations, starts
    a new reconciliation epoch and checkpoints first. overview(workspace) gives a run's next output or raises.
    With page, prints that page of obligations instead."""
    records = Path(root) / ".orchestrate"
    lid = lead_id(handle)
    store = store or os.environ.get(STORE_ENV) or None
    q = shlex.quote
    resume_cmd = f"{cli} resume --root {q(str(root))} --handle {q(handle)}"
    faults, finished = [], []
    with records_lock(records):
        lead, path, fault = find_lead(records, handle)
        runtime = binding.inspect(root, lead, hook_protocol=hook_protocol, hook_skill=hook_skill)
        problems = runtime["mismatches"] + runtime["hookMismatches"]
        marker = records / ".history-conflict"
        if (records / "migrations/pending.json").exists() or (marker.exists() and marker.read_text().startswith("migration pending")):
            problems.insert(0, "migration pending: finish the fenced transition before resuming")
        if problems or (fault and "unsupported version" in fault):
            command = f"{runtime['invocation']['recover']} binding --root {q(str(root))} --handle {q(handle)}"
            card = {"card": 1, "lead": lid, "role": "unknown until recovered", "faults": problems or [fault],
                    "next": f"Check `{command}`; use a matching helper or whole-generation migration before resuming."}
            if not fits(card):
                card["faults"] = ["runtime mismatch: see recover.py binding"]
            return card
        try:
            finished = recover(records)
        except Refusal as err:
            faults.append(str(err))
        lead, path, fault = find_lead(records, handle)
        if lead and not faults:
            try:
                require_binding(records, lead)
                check_members(records, lead)
                check_store_history(records, lead, store)
            except Refusal as err:
                faults.append(str(err))
        if lead and not faults and page is None:
            lead["epoch"] = {"number": lead["epoch"]["number"] + 1, "startedAt": now()}
            if hook:
                host = lead["hosts"].setdefault(hook, {})
                host.update(hook="exercised", at=now(), entry={"status": "exercised"})
                host.setdefault("turnEnd", {"status": "unavailable"})
            if store and store != lead.get("store"):
                lead["store"] = store
            goals, _ = goals_of(records, lead["id"])
            if goals:
                import routing
                routing.capture(routing.lead_reader(records, lead, goals))
            lead["revision"] += 1
            writes = [(path, file_sha(path), encode(lead))]
            runs, _ = runs_of(records, {g["id"] for g in goals})
            import lifecycle
            for run in runs:
                sidecar = run / lifecycle.SIDECAR
                if sidecar.exists():
                    before = file_sha(sidecar)
                    data = lifecycle.load(run)
                    lifecycle.start_epoch(data, handle)
                    writes.append((sidecar, before, encode(data)))
            commit(records, "resume", writes)
    unattached = []
    for run in run_dirs(records):
        if parent_path(run).exists():
            continue
        try:
            if json.loads((run / "state.json").read_text(encoding="utf-8"))["run"]["writer"] == handle:
                unattached.append(run.name)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if lead is None:
        locator, _ = read_locator(store, lid)
        if fault and "fenced out" in fault:
            return {"card": 1, "lead": lid, "role": None, "faults": [fault],
                    "next": "Ownership transferred. Do not write or restore a previous revision."}
        if fault or locator:
            why = fault or f"no lead record for {handle} under {records}, but {locator_path(store, lid)} names " \
                           f"checkpoint generation {locator['generation']}"
            step_ = (f"run `{cli} restore --root {q(str(root))} --handle {q(handle)}"
                     + (f" --store {q(str(store))}`" if store else "`")
                     + ", then resume again" if locator else
                     "recover the whole generation with the matching runtime, then resume again")
            return {"card": 1, "lead": lid, "handle": handle, "role": "unknown until recovered",
                    "faults": [f"recovery fault: {why}"],
                    "next": f"Do not start over or initialize anything: {step_}."}
        if unattached:
            return {"card": 1, "lead": lid, "role": "lead awaiting import", "faults": faults,
                    "unattached": unattached if len(str(unattached).encode()) < 2500 else {"count": len(unattached)},
                    "next": f"Run `{cli} import --root {q(str(root))} --handle {q(handle)}`, then resume."}
        return {"card": 1, "lead": lid, "handle": handle, "role": None, "faults": faults,
                "next": f"{handle} leads no orchestrated work under {root}, and no store names it. If you expected "
                        f"a lead here, look for its store and pass --store."}
    goals, goal_faults = goals_of(records, lead["id"])
    runs, run_faults = runs_of(records, {goal["id"] for goal in goals})
    faults += goal_faults + run_faults
    seen = []
    for run in runs:
        try:
            seen.append((run, overview(run)))
        except Exception:  # do not quote private output or prescribe restoring data for a code failure
            faults.append(f"recovery fault: cannot evaluate {run.name}. Have the recorder maintainer check next "
                          "on this run before launching or accepting its work.")
            seen.append((run, None))
    if page is None and not faults:
        try:
            checkpoint(records, lead["id"])
        except Refusal as err:
            faults.append(str(err))
    items = obligations(lead, [(run.name, out) for run, out in seen])
    from health import diagnostics
    try:
        items.extend(("hook-fault", diagnostics.describe(fault)) for fault in diagnostics.read(records, handle)
                     if fault["operation"] != "action")  # action gates come from the current evaluation
    except diagnostics.ERRORS:
        items.append(("hook-fault", diagnostics.MANUAL))
    pages = pages_of(items)
    listing = sha(json.dumps(items).encode())[:12]
    if page is not None:
        if not 1 <= page <= max(1, len(pages)):
            raise Refusal(f"there are {len(pages)} page(s) of obligations; ask for one from 1 to {len(pages)}")
        return {"lead": lead["id"], "page": page, "pages": len(pages), "count": len(items), "listDigest": listing,
                "items": pages[page - 1] if pages else []}
    by_goal = {}
    for run, out in seen:
        link, _ = read_record(parent_path(run))
        by_goal.setdefault(link["goal"], []).append((run, out))
    open_runs = [(run, out) for run, out in seen if out is not None and (
        out["toClose"] or out["gates"] or out["running"] or out["reserved"] or
        any(a["type"] != "report" or "lifecycle" in out for a in out["actions"]) or
        (not out["settled"] and not out.get("withdrawn") and out.get("delivery", "open") == "open"))]
    open_runs.sort(key=lambda pair: not pair[1]["actions"])
    if faults:
        next_step = "Resolve the recovery faults listed above before any other step; missing or damaged files " \
                    "never authorize starting over."
    elif unattached:
        next_step = f"Run `{cli} import --root {q(str(root))} --handle {q(handle)}` to link {', '.join(unattached)} to a goal."
    elif open_runs:
        next_step = f"Run `{cli} next {q(str(open_runs[0][0]))}` and follow doNow."
    elif items:
        next_step = f"Read every page with `{resume_cmd} --page N`, then clear each obligation."
    else:
        next_step = "Idle: no open run or obligation. Wait for the owner's next request; classify it as " \
                    "clarification, continuation, new goal or information request before attaching it to a goal."
    harness_hooks, hook_gap = hook_coverage(root, lead)
    card = {
        "card": 1,
        "role": f"You are orchestrating lead {lead['id']} ({handle}) and keep the role until the owner releases or "
                f"transfers it. Load full records before acting. Skill text: {skill_text}",
        "lead": lead["id"], "status": lead["status"], "revision": lead["revision"],
        "ownershipRevision": lead["ownershipRevision"], "epoch": lead["epoch"]["number"],
        "storage": health(records, lead),
        "hooks": harness_hooks or "none known: offer explicit resume where no hook brings you back",
        "recovered": finished, "pending": pending(records), "faults": faults, "unattached": unattached,
        "goals": [{"id": goal["id"], "status": goal["status"], "outcome": goal["outcome"],
                   "criteria": {"count": len(goal["criteria"]), "digest": goal["criteriaDigest"]},
                   "evidenceGaps": sum(1 for c in goal["criteria"]
                                       if not any(e.get("criterion") == c["id"] for e in goal["evidence"])),
                   "record": str(goal_path(records, goal["id"])),
                   "runs": [run.name for run, _ in by_goal.get(goal["id"], [])]}
                  for goal in goals if goal["status"] == "open"],
        "closedGoals": sum(1 for goal in goals if goal["status"] != "open"),
        "budgets": [{"run": run.name, "settled": out["settled"], "launchesUsed": out["launches"]["used"],
                     "planningGaps": len(out.get("decisionQueue", {}).get("gaps", [])),
                     "openWorkers": out["workers"]["running"] + out["workers"]["finishedStillOpen"],
                     "policyRevision": out.get("policyRevision")} for run, out in seen if out is not None],
        "obligations": {"count": len(items), "pages": len(pages), "listDigest": listing,
                        "items": pages[0] if len(pages) == 1 else [],
                        "pageCommand": f"{resume_cmd} --page N" if items else None},
        "next": next_step,
    }
    if hook_gap:
        card["hookFacts"] = hook_gap
    if taken := {run.name: out["leadsWord"] for run, out in seen if out and out.get("leadsWord")}:
        first, *others = taken
        card["leadsWord"] = taken[first] + (f" The same holds in {', '.join(others)}." if others else "")
    if "untracked" in (cursor := lead.get("cursors", {}).get("lead", {})):
        card["intake"] = {"through": cursor.get("through"), "untracked": cursor["untracked"], "gap": cursor["gap"]}
    if any((run / "watchdog.paused").exists() for run in runs):
        card["monitoring"] = MONITORING_PAUSED
    if items and not faults and (len(pages) > 1 or not fits(card)):
        card["obligations"]["items"] = []
        card["next"] = (f"Read pages 1 through {len(pages)} with `{resume_cmd} --page N` before acting. "
                        "Use top-level items and match listDigest to obligations.listDigest.")
    return shrink(card)


def shrink(card):
    """Fit the card in CARD_BYTES without cutting any text short: whole fields give way to counts and record
    references, least needed first."""
    if fits(card):
        return card
    card["obligations"]["items"] = []  # every one stays on its page
    for goal in card["goals"]:
        if not fits(card):
            goal["outcome"] = {"see": goal["record"]}  # a reference, never a shortened outcome
    if not fits(card):
        card["budgets"] = {"runs": len(card["budgets"]), "see": "next on each run"}
    if not fits(card):
        card["goals"] = {"open": len(card["goals"]), "see": "goals/ under .orchestrate"}
    if not fits(card) and isinstance(card["hooks"], dict):
        card["hooks"] = {"exercised": sorted(k for k, v in card["hooks"].items() if v == "exercised"),
                         "see": harness_facts.SAVED}
    for key in ("recovered", "pending", "unattached", "faults"):
        if not fits(card) and len(card[key]) > 1:
            card[key] = {"count": len(card[key]), "first": card[key][0]}
    return card


def hook_coverage(root, lead):
    """({harness: how a hook brings this lead back there}, why the saved facts cannot be read or None), for every
    harness harness-discovery saved in the repository and every host whose hook has run: "exercised"; "untested:
    <event>", the compaction or nearest event discovery found, which no hook has proved yet; or "none", where the
    lead must offer explicit resume. Unreadable facts are reported, never refused: a lead needs its card to resume."""
    try:
        saved, gap = harness_facts.load(root) or {}, None
    except ValueError as err:
        saved, gap = {}, str(err)
    exercised = {harness_facts.slug(name): name for name, value in lead.get("hosts", {}).items()
                 if isinstance(value, dict) and value.get("hook") == "exercised"}
    out = {}
    for name, entry in saved.get("harnesses", {}).items():
        known = harness_facts.names(name, entry) & exercised.keys()
        if known:
            out[name] = "exercised"
            for key in known:
                exercised.pop(key)
            continue
        compaction = entry.get("compaction") if isinstance(entry, dict) else None
        compaction = compaction if isinstance(compaction, dict) else {}
        events = [compaction.get(key) for key in ("context_event", "nearest_event")]
        event = next((fact["name"] for fact in events if isinstance(fact, dict) and fact.get("name")), None)
        out[name] = f"untested: {event}" if event else "none"
    out.update({name: "exercised" for name in exercised.values()})
    return out, gap


def check_store_history(records, lead, store):
    require_consistent_history(records)
    if lead.get("rehearsal") and store and store != lead["store"]:
        raise Refusal("use only the rehearsal store; unset ORCHESTRATE_STORE in the trial shell")
    locator, fault = read_locator(store or lead.get("store"), lead["id"])
    if fault:
        raise Refusal(f"recovery fault: {fault}")
    if locator:
        point, fault = verified_checkpoint(locator)
        if fault:
            raise Refusal(f"recovery fault: {fault}")
        check_lineage(point, records.parent)


def pointers(root, handle, cli, skill_text, store=None, hook=None, hook_protocol=None, hook_skill=None):
    q = shlex.quote
    via = f" --hook {q(hook)}" if hook else ""
    if hook_protocol:
        via += f" --hook-protocol {hook_protocol} --hook-skill {q(hook_skill)}"
    """(text, paths) for harness hooks: one pointer per lead with a record under root (for handle, when given),
    including an idle one, and a fault for a lead whose record cannot be read or is gone while a store still
    names it. Only a proven history conflict writes a fence, before the hook reports it."""
    records = Path(root) / ".orchestrate"
    texts, paths, seen = [], [], set()
    for path in sorted((records / "leads").glob("*.json")):
        record, fault = read_record(path)
        if fault:
            if handle is None or path.stem == lead_id(handle):
                who = handle or path.stem
                texts.append(f"Orchestrating-work recovery fault: {fault}. Do not start over: run `{cli} resume "
                             f"--root {q(str(root))} --handle {q(who)}`, which says how to restore it.")
                paths.append(str(records / "leads"))
            continue
        if handle is not None and record["handle"] != handle or record["status"] != "active":
            continue
        seen.add(record["handle"])
        try:
            require_binding(records, record)
            check_store_history(records, record, store or os.environ.get(STORE_ENV))
        except Refusal as err:
            texts.append(f"Orchestrating-work {err}")
            paths.append(str(records / "leads"))
            continue
        goals, _ = goals_of(records, record["id"])
        runs, _ = runs_of(records, {goal["id"] for goal in goals if goal["status"] == "open"})
        waiting = " A pending operation will be finished first." if pending(records) else ""
        texts.append(f"You lead orchestrated work as {record['handle']}, with {len(runs)} run(s) on open goals.{waiting} "
                     f"Before anything else run `{cli} resume --root {q(str(root))} --handle {q(record['handle'])}{via}`: it restores "
                     f"your role, goals, obligations and next step. Read {skill_text} if you no longer hold the "
                     f"skill's text.")
        paths.append(str(records / "leads"))
    store = store or os.environ.get(STORE_ENV)
    if handle is not None and handle not in seen and not texts and store:
        locator, _ = read_locator(store, lead_id(handle))
        if locator:
            texts.append(f"Orchestrating-work recovery fault: {handle} leads orchestrated work, but its lead record "
                         f"is gone from {records}. Do not start over: run `{cli} resume --root {q(str(root))} --handle "
                         f"{q(handle)} --store {q(str(store))}`, which says how to restore it.")
    return texts, sorted(set(paths)), seen
