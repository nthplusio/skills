"""Resolve proof obligations from enabled review references and check pinned observations."""
from pathlib import Path
import re


KINDS = {"browser", "migration-identity", "migration-runtime", "independent"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _kinds(values):
    if not isinstance(values, list) or any(not _text(v) or v not in KINDS for v in values):
        raise ValueError("required_proof must list kinds from: " + ", ".join(sorted(KINDS)))
    return set(values)


def configured(policy):
    """Map each enabled reference with explicit directives to its proof kinds."""
    references = policy.get("references")
    if not isinstance(references, dict):
        raise ValueError("resolve the review policy before checking proof")
    requirements = {}
    for name, paths in references.items():
        if not isinstance(paths, list) or not paths:
            raise ValueError(f"{name}: missing configured reference files")
        for path in paths:
            if not _text(path):
                raise ValueError(f"{name}: invalid reference path")
            try:
                lines = Path(path).read_text().splitlines()
            except OSError as error:
                raise ValueError(f"{name}: cannot read proof policy: {error}") from error
            for line in lines:
                if not line.strip().startswith("review-proof"):
                    continue
                key, _, values = line.strip().partition(":")
                if key != "review-proof" or not values.strip():
                    raise ValueError(f"{path}: expected review-proof: <kinds>")
                requirements.setdefault(name, set()).update(_kinds(values.split()))
    return requirements


def required(item, policy):
    kinds = _kinds(item.get("required_proof", []))
    for name, obligations in configured(policy).items():
        refs = item.get("references")
        matches = [r for r in refs if isinstance(r, dict) and r.get("ref") == name] if isinstance(refs, list) else []
        if (len(matches) != 1 or not _text(matches[0].get("note"))
                or matches[0].get("status") not in ("na", "checked")):
            raise ValueError(f"{name}: proof applicability needs one checked or na reference with a reason")
        if matches[0]["status"] == "checked":
            kinds.update(obligations)
    return kinds


def _record(item, kind, record):
    if not isinstance(record, dict):
        raise ValueError(f"{kind}: missing proof record")
    for field in ("head", "base"):
        pin = item.get(field)
        if not _text(pin) or not re.fullmatch("[0-9a-f]{40}", pin) or record.get(field) != pin:
            raise ValueError(f"{kind}: proof must match the reviewed {field}")
    if not all(_text(record.get(field)) for field in ("environment", "location")):
        raise ValueError(f"{kind}: supply the environment and evidence location")
    if (record.get("result") != "pass" or record.get("gaps") != [] or record.get("exit_code", 0) != 0
            or record.get("exclusions", []) != []):
        raise ValueError(f"{kind}: proof failed, unverified or has coverage gaps")


def _identities(item):
    proof = item.get("proof")
    records = proof.get("migration-identity") if isinstance(proof, dict) else None
    if not isinstance(records, list) or not records:
        raise ValueError("migration-identity: supply history and checksum evidence before renaming")
    pairs = set()
    for record in records:
        _record(item, "migration-identity", record)
        if (not all(_text(record.get(key)) for key in ("old", "new", "history", "checksum"))
                or record["old"] == record["new"] or record.get("applied") is not False):
            raise ValueError("migration-identity: need distinct paths, history and checksum proving unapplied; "
                             "preserve applied identities and add a corrective migration")
        pairs.add((record["old"], record["new"]))
    return pairs


def require_identity(item, old_path, new_path):
    """Check a specific proposed rename before a write, without requiring post-fix runtime proof."""
    if (old_path, new_path) not in _identities(item):
        raise ValueError(f"migration-identity: no proof for {old_path} -> {new_path}")


def require(item, policy):
    """Validate runtime records; the caller enforces independent review when returned."""
    kinds = required(item, policy)
    if "migration-identity" in kinds:
        _identities(item)
    proof = item.get("proof")
    for kind in sorted(kinds & {"browser", "migration-runtime"}):
        record = proof.get(kind) if isinstance(proof, dict) else None
        _record(item, kind, record)
        states = record.get("states")
        if not isinstance(states, dict) or not states or not all(map(_text, states)):
            raise ValueError(f"{kind}: supply actual state observations")
        if kind == "browser":
            if (record.get("rendered") is not True or not _text(record.get("browser"))
                    or not _text(record.get("page")) or not all(map(_text, states.values()))):
                raise ValueError("browser: identify browser and page and describe each rendered state")
        else:
            if record.get("mode") != "real" or record.get("disposable") is not True or not _text(record.get("engine")):
                raise ValueError("migration-runtime: run on a disposable real engine, not a simulation")
            if not {"forward", "data"} <= states.keys() or not {"rollback", "restore"} & states.keys():
                raise ValueError("migration-runtime: exercise forward, data and rollback or restore")
            for name, state in states.items():
                if not isinstance(state, dict) or state.get("result") != "pass" or not _text(state.get("observed")):
                    raise ValueError(f"migration-runtime: {name} failed or lacks an observation")
    return kinds
