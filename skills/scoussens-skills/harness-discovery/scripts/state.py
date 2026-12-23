#!/usr/bin/env python3
"""Check, resolve, and migrate the saved state in <repository>/.nthplusio-skills/.

  state.py check [discovery] [--root DIR]
  state.py resolve --harness NAME [--root DIR]
  state.py migrate [--dry-run] [--root DIR]
  state.py seed --harness NAME [--force] [--root DIR]
  state.py due --harness NAME [--max-age-days N] [--root DIR]
  state.py stamp --harness NAME [--root DIR]
  state.py adapters [--root DIR]
  state.py export --harness NAME [--root DIR]

check    Validates discovery.json and the registry shipped beside this skill,
         and notes when discovery.json is not tracked by Git.
resolve  Prints one harness's discovery entry. NAME is its saved key, that
         key's slug, or one of the names the entry lists under `aliases`; every
         command that takes --harness accepts the same. `adapters` lists the files named for this harness that the
         skills installed beside this one ship.
migrate  Moves discovery.json saved by earlier versions of these skills into
         .nthplusio-skills/, upgrades it to the current schema, checks it, and
         prints a JSON summary. Files nothing reads any more, such as the
         retired orchestration configuration, stay where they are and are
         listed under "left".
seed     Copies the registry entry for NAME (registry/<slug>.json beside this
         skill) into discovery.json when the repository has none, and runs the
         entry's fingerprint command: fresh means the running harness still
         matches the entry, stale means it changed, unverifiable means the
         command did not run. --force replaces an existing entry. The entry
         keeps the registry's observed_at, the time it was last evaluated.
due      Says whether NAME needs a new evaluation. The first line starts with
         `current` or `due`; each reason follows on its own line. missing: no
         saved entry. unmapped: no agent is mapped under `terms`.
         compaction: a fact under `compaction` is null or missing, as in every
         entry saved before those facts existed; the line names them.
         unexercised: the entry's basis is documentation, so nothing in it was
         tried in the harness. aged: observed_at is older than the
         `discovery.max_age_days` setting (0 turns the age rule off). changed:
         the fingerprint command reports another value.
stamp    Records a finished evaluation made inside the harness: sets
         observed_at to now, basis to observed, and the fingerprint to the
         value the running harness reports. Refuses an entry with nothing
         mapped under `terms` or a fact missing under `compaction`.
adapters Prints which harnesses each installed skill ships a file for, and
         under `missing` each known harness such a skill has no file for.
export   Writes the repository's entry for NAME back to the registry with the
         repository's own path scrubbed and the fingerprint value refreshed.

No command invokes harness tools. --root defaults to the Git repository that
holds the working directory.
"""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys


STATE_DIR = ".nthplusio-skills"
SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE = SKILL_DIR / "assets" / "discovery.template.json"
DECLARATION = SKILL_DIR / "config" / "discovery.section.json"
WORKSPACES = ("shared", "isolated", "selectable", "unknown")
# observed: inspected inside the harness. documentation: written from its documentation alone.
BASES = ("observed", "documentation")
# How a launcher learns an agent finished. each: every agent's result reaches the launcher by
# itself, so it can act on one while the others run. together: results arrive only once every
# agent started with it has finished, or the call holds the launcher. pull: nothing arrives.
COMPLETIONS = ("each", "together", "pull")
# What starts an agent: a tool the session can call, a shell command, an API or SDK that needs
# a credential, or only the user.
LAUNCHERS = ("tool", "shell", "api", "user")
# Where a compaction fact came from. exercised: seen in a session of that harness whose context
# was compacted. documented: read in its documentation or an official statement.
EVIDENCE = ("exercised", "documented")
# The compaction facts that name an event the harness runs, and where it is configured.
EVENT_FACTS = ("context_event", "summary_event", "nearest_event")
# Folders in which a skill keeps one file or folder per harness, named by the harness slug.
ADAPTER_DIRS = ("adapters", "dialects", "harness", "references")
FILES = {"discovery": "discovery.json"}
CURRENT = {"discovery": 2}
OWNER = "harness-discovery"
# A failure that already says what to run must not gain a second skill name.
HINTS = ("run harness-discovery", "run state.py migrate")


def with_owner(message):
    """Append the skill that owns the saved file, unless a hint is already present."""
    text = str(message)
    if any(hint in text for hint in HINTS):
        return text
    return f"{text}; run {OWNER}"


def load_saved(path):
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        raise ValueError(f"{path.name} is not valid JSON")


# Earlier homes of the saved state, oldest first. Each held discovery.json, and
# the retired orchestration skills' config.json beside it.
LEGACY_DIRS = (".orchestration",)


def text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be nonempty text")


def texts(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list of text")
    for item in value:
        text(item, label)


def slug(name):
    """`Claude Code` -> `claude-code`: the name callers use for files and flags."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def names(key, facts):
    """Every slug a harness answers to: its key and each name under `aliases`."""
    aliases = facts.get("aliases") if isinstance(facts, dict) else None
    return {slug(key), *(slug(alias) for alias in aliases or [] if isinstance(alias, str))}


def find(harnesses, name):
    """The saved key that `name` means, by key, slug or alias, or None."""
    if not isinstance(harnesses, dict):
        return None
    if name in harnesses:
        return name
    found = [key for key, facts in harnesses.items() if slug(name) in names(key, facts)]
    return found[0] if len(found) == 1 else None


def check_version(document, kind):
    found = document["schema_version"]
    if found == CURRENT[kind]:
        return
    if type(found) is int and found < CURRENT[kind]:
        raise ValueError(f"{kind} schema_version {found} is older than {CURRENT[kind]}; run state.py migrate")
    raise ValueError(f"unsupported {kind} schema_version {found!r}; update these skills")


def our_terms():
    """The pack's own names for an agent the coordinator can start. The template is their one home."""
    template = json.loads(TEMPLATE.read_text())
    return tuple(next(iter(template["harnesses"].values()))["terms"])


def check_terms(name, facts):
    """`terms` maps each of our terms to the harness's own agents. A term the harness cannot
    serve keeps an empty list."""
    terms = facts["terms"]
    known = our_terms()
    if not isinstance(terms, dict) or set(terms) != set(known):
        raise ValueError(f"{name}.terms must have exactly the keys {', '.join(known)}")
    natives = set()
    for term in known:
        if not isinstance(terms[term], list):
            raise ValueError(f"{name}.terms.{term} must be a list")
        for agent in terms[term]:
            for field in ("native", "tool"):
                text(agent[field], f"{name}.terms.{term}.{field}")
            for field in ("model", "effort"):
                if agent[field] is not None and type(agent[field]) is not bool:
                    raise ValueError(f"{name}.terms.{term}.{field} must be boolean or null")
            if agent["workspace"] not in WORKSPACES:
                raise ValueError(f"{name}.terms.{term}.workspace must be one of {', '.join(WORKSPACES)}")
            if agent.get("notes") is not None:
                text(agent["notes"], f"{name}.terms.{term}.notes")
            for field, allowed in (("completion", COMPLETIONS), ("launch", LAUNCHERS)):
                if agent.get(field) is not None and agent[field] not in allowed:
                    raise ValueError(f"{name}.terms.{term}.{field} must be one of {', '.join(allowed)}")
            if agent.get("follow_up") is not None and type(agent["follow_up"]) is not bool:
                raise ValueError(f"{name}.terms.{term}.follow_up must be boolean or null")
            if agent["native"] in natives:
                raise ValueError(f"{name}.terms names {agent['native']} twice; one native agent maps to one term")
            natives.add(agent["native"])
        if terms[term] and facts[f"{term}_term"] not in [agent["native"] for agent in terms[term]]:
            raise ValueError(f"{name}.{term}_term must be the native name of an agent under terms.{term}")


def our_compaction_facts():
    """The facts an entry records about a compaction of the agent's context. The template is their one home."""
    template = json.loads(TEMPLATE.read_text())
    return tuple(next(iter(template["harnesses"].values()))["compaction"])


def check_compaction(name, facts):
    """`compaction` holds the template's facts and nothing else. A fact is null (not established) or an
    object that says what was found, whether it was seen in a compacted session or read in the
    documentation, and where. An event fact also names the event and where it is configured."""
    compaction = facts["compaction"]
    known = our_compaction_facts()
    if not isinstance(compaction, dict) or set(compaction) != set(known):
        raise ValueError(f"{name}.compaction must have exactly the keys {', '.join(known)}")
    for key in known:
        fact = compaction[key]
        if fact is None:
            continue
        label = f"{name}.compaction.{key}"
        expected = {"text", "basis", "source"} | ({"name", "configured"} if key in EVENT_FACTS else set())
        if not isinstance(fact, dict) or set(fact) != expected:
            raise ValueError(f"{label} must be null or an object with exactly the keys {', '.join(sorted(expected))}")
        for field in ("text", "source"):
            text(fact[field], f"{label}.{field}")
        if fact["basis"] not in EVIDENCE:
            raise ValueError(f"{label}.basis must be one of {', '.join(EVIDENCE)}")
        if fact["basis"] == "exercised" and facts.get("basis") == "documentation":
            raise ValueError(f"{label} is exercised, but {name}.basis says nothing in this entry was tried in the harness")
        if key in EVENT_FACTS:
            for field in ("name", "configured"):
                if fact[field] is not None:
                    text(fact[field], f"{label}.{field}")
            if (fact["name"] is None) != (fact["configured"] is None):
                raise ValueError(f"{label}: name and configured are both text or both null")


def mapped(facts):
    return any(facts.get("terms", {}).get(term) for term in our_terms())


def unrecorded(facts):
    """The compaction facts an entry does not establish. An entry saved before they existed has all of them."""
    compaction = facts.get("compaction")
    compaction = compaction if isinstance(compaction, dict) else {}
    return [key for key in our_compaction_facts() if compaction.get(key) is None]


def check_discovery(discovery):
    check_version(discovery, "discovery")
    repository = discovery["repository"]
    for field in ("guidance", "ticket_sources", "notes"):
        texts(repository[field], f"repository.{field}")
    if repository["ticket_template"] is not None:
        text(repository["ticket_template"], "repository.ticket_template")
    if not isinstance(discovery["harnesses"], dict) or not discovery["harnesses"]:
        raise ValueError("harnesses must contain a discovered harness name")
    slugs = {}
    for name, facts in discovery["harnesses"].items():
        text(name, "harness name")
        key = slug(name)
        if not key:
            raise ValueError(f"{name}: a harness name needs letters or digits")
        if key in slugs:
            raise ValueError(f"{slugs[key]} and {name} share the slug {key}; harness names must differ in letters or digits")
        slugs[key] = name
        if "aliases" in facts:
            texts(facts["aliases"], f"{name}.aliases")
        for field in ("context", "delegate_term", "helper_term"):
            text(facts[field], f"{name}.{field}")
        observed = datetime.fromisoformat(facts["observed_at"].replace("Z", "+00:00"))
        if observed.tzinfo is None:
            raise ValueError("observed_at needs a timezone")
        texts(facts["sources"], f"{name}.sources")
        if not facts["sources"]:
            raise ValueError("sources must identify the inspected tools or documentation")
        for section, fields in {
            "delegates": ("launch", "inspect", "message", "collect", "close", "resume"),
            "helpers": ("invoke", "collect"),
            "monitoring": ("notifications", "wait", "wake"),
            "skills": ("load",),
            "evidence": ("transfer", "retain_before_close"),
        }.items():
            for field in fields:
                if facts[section][field] is not None:
                    text(facts[section][field], f"{name}.{section}.{field}")
        if facts["delegates"]["workspace_model"] not in ("shared", "isolated", "selectable", "unknown"):
            raise ValueError("delegates.workspace_model must describe workspace sharing")
        for field in ("blocks_caller", "follow_up"):
            if facts["helpers"][field] is not None and type(facts["helpers"][field]) is not bool:
                raise ValueError(f"helpers.{field} must be boolean or null")
        text(facts["skills"]["brief"], "skills.brief")
        for section, fields in {"helpers": ("readonly", "definitions"), "skills": ("locations", "reload", "frontmatter"),
                                "instructions": ("user", "project"), "models": ("select", "list")}.items():
            if section not in facts:
                continue
            if not isinstance(facts[section], dict):
                raise ValueError(f"{name}.{section} must be an object")
            for field in fields:
                if facts[section].get(field) is not None:
                    text(facts[section][field], f"{name}.{section}.{field}")
        if facts.get("ask_user") is not None:
            text(facts["ask_user"], f"{name}.ask_user")
        if "terms" in facts:
            check_terms(name, facts)
        if "compaction" in facts:
            check_compaction(name, facts)
        if facts.get("basis") is not None and facts["basis"] not in BASES:
            raise ValueError(f"{name}.basis must be one of {', '.join(BASES)}")
        if "fingerprint" in facts:
            for field in ("command", "value"):
                if facts["fingerprint"].get(field) is not None:
                    text(facts["fingerprint"][field], f"{name}.fingerprint.{field}")
        texts(facts["limitations"], "limitations")
        if not isinstance(facts["artifacts"], list):
            raise ValueError("artifacts must be a list")
        seen = set()
        for artifact in facts["artifacts"]:
            for field in ("id", "label", "present", "update", "audience"):
                text(artifact[field], f"artifact.{field}")
            if artifact["id"] in seen:
                raise ValueError("artifact IDs must be unique per harness")
            seen.add(artifact["id"])
            for field in ("interaction", "auto_refresh"):
                if artifact.get(field) is not None:
                    text(artifact[field], f"artifact.{field}")
    for name, facts in discovery["harnesses"].items():
        for alias in facts.get("aliases") or []:
            key = slug(alias)
            if not key:
                raise ValueError(f"{name}.aliases: {alias} needs letters or digits")
            if key in slugs:
                raise ValueError(f"{name}.aliases: {alias} is already the name or an alias of {slugs[key]}; "
                                 "one name means one harness")
            slugs[key] = name
    if "REPLACE_WITH_" in json.dumps(discovery):
        raise ValueError("replace every template placeholder with a discovered value")


def repository_root(given):
    if given:
        return Path(given).expanduser().resolve()
    found = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if found.returncode:
        raise ValueError("not inside a Git repository; pass --root")
    return Path(found.stdout.strip()).resolve()


def state_path(root, kind):
    return root / STATE_DIR / FILES[kind]


def legacy_files(root):
    return [path for name in LEGACY_DIRS for path in (root / name / FILES["discovery"],) if path.is_file()]


def saved(root, kind):
    """The current file and its document, or an error naming what to run."""
    path = state_path(root, kind)
    if path.is_file():
        return path, load_saved(path)
    legacy = legacy_files(root)
    if legacy:
        raise ValueError(f"legacy state at {legacy[0]}; run state.py migrate")
    raise ValueError(f"no {FILES[kind]} in {path.parent}; run {OWNER}")


def registry_dir():
    """Shared harness facts shipped with this skill, one file per harness slug. Tests point
    NTHPLUSIO_REGISTRY at their own directory."""
    return Path(os.environ.get("NTHPLUSIO_REGISTRY") or SKILL_DIR / "registry")


def registry_aliases(path):
    try:
        return names(path.stem, json.loads(path.read_text()).get("entry")) - {path.stem}
    except (OSError, ValueError, AttributeError):
        return set()


def registry_entry(name):
    """The registry file named for this harness, or the one that lists the name as an alias."""
    path = registry_dir() / f"{slug(name)}.json"
    if not path.is_file() and registry_dir().is_dir():
        path = next((other for other in sorted(registry_dir().glob("*.json")) if slug(name) in registry_aliases(other)), path)
    if not path.is_file():
        raise ValueError(f"no registry entry for {name} at {path}; run harness-discovery in it, then export")
    document = json.loads(path.read_text())
    for key in ("name", "fingerprint", "entry"):
        document[key]
    return path, document


def check_registry():
    """Every registry file is one valid harness entry. The repository section comes from the template."""
    paths = sorted(registry_dir().glob("*.json")) if registry_dir().is_dir() else []
    if not paths:
        return 0
    template = json.loads(TEMPLATE.read_text())
    together = {}
    for path in paths:
        try:
            _, document = registry_entry(path.stem)
            together[document["name"]] = document["entry"]
            check_discovery({"schema_version": CURRENT["discovery"], "repository": template["repository"],
                             "harnesses": {document["name"]: document["entry"]}})
            if slug(document["name"]) != path.stem:
                raise ValueError(f"name {document['name']!r} does not match the file")
        except (KeyError, ValueError, json.JSONDecodeError) as error:
            raise ValueError(f"registry/{path.name}: {error}")
    try:
        # One name must not mean two shipped harnesses.
        check_discovery({"schema_version": CURRENT["discovery"], "repository": template["repository"], "harnesses": together})
    except ValueError as error:
        raise ValueError(f"registry: {error}")
    return len(paths)


def fingerprint(spec):
    """Run the entry's fingerprint command. fresh when its first token equals the recorded value,
    stale when it differs, unverifiable when the command is missing or fails."""
    command, value = spec.get("command"), spec.get("value")
    if not command:
        return "unverifiable", None
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "unverifiable", None
    observed = (result.stdout.split() or [""])[0]
    if result.returncode or not observed:
        return "unverifiable", None
    return ("fresh" if observed == value else "stale"), observed


def seed(root, name, force=False):
    """Copy a registry entry into discovery.json unless the harness already has one, and say
    whether the running harness still matches the entry's fingerprint."""
    path, document = registry_entry(name)
    state = state_path(root, "discovery")
    if state.is_file():
        discovery = load_saved(state)
    else:
        template = json.loads(TEMPLATE.read_text())
        discovery = {"schema_version": CURRENT["discovery"], "repository": template["repository"], "harnesses": {}}
    key = document["name"]
    known_as = [key, name, *(document["entry"].get("aliases") or [])]
    existing = next((found for found in (find(discovery["harnesses"], other) for other in known_as) if found), None)
    status, observed = fingerprint(document["fingerprint"])
    lines = [f"{status} {slug(key)} registry={document['fingerprint'].get('value')} observed={observed or 'none'}"]
    if existing and not force:
        lines.append(f"kept {existing} in {state}")
        return lines
    entry = deepcopy(document["entry"])
    entry["fingerprint"] = deepcopy(document["fingerprint"])
    source = f"registry/{path.name}"
    if source not in entry["sources"]:
        entry["sources"].append(source)
    if existing:
        discovery["harnesses"].pop(existing)
    discovery["harnesses"][key] = entry
    check_discovery(discovery)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(discovery, indent=2) + "\n")
    lines.append(f"{'replaced' if existing else 'seeded'} {key} in {state}")
    return lines


def fingerprint_spec(key, facts=None):
    """The entry's own fingerprint, else the one its registry file carries."""
    if facts and facts.get("fingerprint"):
        return deepcopy(facts["fingerprint"])
    path = registry_dir() / f"{slug(key)}.json"
    return json.loads(path.read_text())["fingerprint"] if path.is_file() else {"command": None, "value": None}


def max_age_days(root):
    """The `discovery.max_age_days` setting, resolved by the copy of configuring-skills' reader beside this file."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import skills_config
    return skills_config.resolve(root, "discovery", DECLARATION)["values"]["max_age_days"]


def due(root, name, limit=None):
    """Whether a harness needs a new evaluation, and why."""
    path = state_path(root, "discovery")
    if not path.is_file() and legacy_files(root):
        saved(root, "discovery")
    limit = max_age_days(root) if limit is None else limit
    discovery = load_saved(path) if path.is_file() else {"harnesses": {}}
    key = find(discovery["harnesses"], name)
    if key is None:
        return [f"due {slug(name)} reasons=missing", f"missing: no saved entry for {name} in {path}"]
    check_discovery(discovery)
    facts = discovery["harnesses"][key]
    reasons = []
    if not mapped(facts):
        reasons.append(("unmapped", f"no agent is mapped under terms ({', '.join(our_terms())})"))
    if unrecorded(facts):
        reasons.append(("compaction", f"no saved fact for what a compaction keeps and how instructions come back: {', '.join(unrecorded(facts))}"))
    if facts.get("basis") == "documentation":
        reasons.append(("unexercised", "written from documentation; nothing in it was tried in this harness"))
    observed = datetime.fromisoformat(facts["observed_at"].replace("Z", "+00:00"))
    age = (datetime.now(timezone.utc) - observed).days
    if limit > 0 and age > limit:
        reasons.append(("aged", f"evaluated {observed.date()}, {age} days ago; discovery.max_age_days is {limit}"))
    spec = fingerprint_spec(key, facts)
    status, now = fingerprint(spec)
    if status == "stale":
        reasons.append(("changed", f"fingerprint {spec.get('value')} recorded, {now} now"))
    summary = f"evaluated={observed.date()} age={age}d limit={limit}d fingerprint={status}"
    if not reasons:
        return [f"current {slug(key)} {summary}"]
    return [f"due {slug(key)} reasons={','.join(reason for reason, _ in reasons)} {summary}",
            *(f"{reason}: {detail}" for reason, detail in reasons)]


def stamp(root, name):
    """Record that the harness was evaluated now."""
    path, discovery = saved(root, "discovery")
    check_discovery(discovery)
    key = match(discovery["harnesses"], name)
    facts = discovery["harnesses"][key]
    if not mapped(facts):
        raise ValueError(f"{key}: map this harness's agents under terms before stamping the evaluation")
    if unrecorded(facts):
        raise ValueError(f"{key}: record what a compaction keeps under compaction before stamping the evaluation "
                         f"({', '.join(unrecorded(facts))})")
    spec = fingerprint_spec(key, facts)
    status, now = fingerprint(spec)
    if now:
        spec["value"] = now
    if spec.get("command"):
        facts["fingerprint"] = spec
    facts["observed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    facts["basis"] = "observed"
    check_discovery(discovery)
    path.write_text(json.dumps(discovery, indent=2) + "\n")
    return [f"stamped {key} observed_at={facts['observed_at']} fingerprint={spec.get('value') or 'none'}"]


def adapter_files():
    """(skill, harness slug, path) for each file or folder an installed skill names after a
    harness. Tests point NTHPLUSIO_SKILLS at their own directory."""
    skills = Path(os.environ.get("NTHPLUSIO_SKILLS") or SKILL_DIR.parent)
    for skill in sorted(path for path in skills.iterdir() if path.is_dir()):
        for folder in ADAPTER_DIRS:
            if (skill / folder).is_dir():
                for path in sorted((skill / folder).iterdir()):
                    yield skill.name, (path.stem if path.is_file() else path.name), f"{skill.name}/{folder}/{path.name}"


def adapters(slugs):
    return [path for _, harness, path in adapter_files() if harness in slugs]


def coverage(root):
    """Which known harnesses each skill serves. A harness is known when the registry or the
    saved discovery has it; a skill counts once it ships a file for any known harness."""
    canonical = {}
    for path in sorted(registry_dir().glob("*.json")) if registry_dir().is_dir() else []:
        canonical[path.stem] = path.stem
        for alias in registry_aliases(path):
            canonical.setdefault(alias, path.stem)
    saved_path = state_path(root, "discovery")
    if saved_path.is_file():
        for key, facts in load_saved(saved_path)["harnesses"].items():
            for name in sorted(names(key, facts), key=lambda found: found != slug(key)):
                canonical.setdefault(name, canonical.get(slug(key), slug(key)))
    known = set(canonical.values())
    served = {}
    for skill, harness, _ in adapter_files():
        if harness in canonical:
            served.setdefault(skill, set()).add(canonical[harness])
    return {"harnesses": sorted(known), "skills": {skill: sorted(found) for skill, found in served.items()},
            "missing": [{"skill": skill, "harness": harness} for skill, found in served.items()
                        for harness in sorted(known - found)]}


def scrub(value, secret):
    """Drop the repository's own path from an entry before it leaves the repository."""
    if isinstance(value, str):
        return value.replace(secret, "<repository>")
    if isinstance(value, list):
        return [scrub(item, secret) for item in value]
    if isinstance(value, dict):
        return {k: scrub(v, secret) for k, v in value.items()}
    return value


def export(root, name):
    """Write the local harness entry back to the registry, without repository facts, and with
    the fingerprint value this harness reports now."""
    _, discovery = saved(root, "discovery")
    check_discovery(discovery)
    key = match(discovery["harnesses"], name)
    entry = scrub(deepcopy(discovery["harnesses"][key]), str(root))
    path = registry_dir() / f"{slug(key)}.json"
    spec = entry.pop("fingerprint", None) or fingerprint_spec(key)
    status, observed = fingerprint(spec)
    if observed:
        spec["value"] = observed
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": key, "fingerprint": spec, "entry": entry}, indent=2) + "\n")
    return [f"exported {key} to {path} ({status}; fingerprint {spec.get('value')})"]


def check(root):
    discovery_path, discovery = saved(root, "discovery")
    check_discovery(discovery)
    lines = [f"PASS: discovery {discovery_path}"]
    inside = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True)
    if inside.returncode == 0 and not tracked(root, discovery_path):
        lines.append(f"NOTE: {discovery_path} is not tracked by Git; add it to a commit so every session reads the same facts")
    entries = check_registry()
    if entries:
        lines.append(f"PASS: registry {entries} entries in {registry_dir()}")
    return lines


def match(harnesses, name):
    found = find(harnesses, name)
    if found is None:
        raise ValueError(f"{name}: no saved discovery for this harness; run harness-discovery in it")
    return found


def resolve(root, name):
    _, discovery = saved(root, "discovery")
    check_discovery(discovery)
    key = match(discovery["harnesses"], name)
    facts = deepcopy(discovery["harnesses"][key])
    facts["harness"] = {"name": key, "slug": slug(key), "context": facts["context"],
                        "delegate_term": facts["delegate_term"], "helper_term": facts["helper_term"]}
    facts["adapters"] = adapters(names(key, facts))
    return facts


# Each step upgrades a document from the version that keys it to the next one.
# A change to a saved file's shape adds a step here and a fixture of the old
# shape under harness-discovery/evals/fixtures/.
def delegate_keys(document):
    """Schema 1 named the addressable agent kind `owner`, the word GLOSSARY.md keeps for the person."""
    document = deepcopy(document)
    for facts in (document.get("harnesses") or {}).values():
        if not isinstance(facts, dict):
            continue
        for old, new in (("owner_term", "delegate_term"), ("owners", "delegates")):
            if old in facts:
                facts[new] = facts.pop(old)
        if isinstance(facts.get("terms"), dict) and "owner" in facts["terms"]:
            facts["terms"]["delegate"] = facts["terms"].pop("owner")
    document["schema_version"] = 2
    return document


UPGRADES = {"discovery": {1: delegate_keys}}


def upgrade(kind, document, path):
    steps = []
    while document.get("schema_version") != CURRENT[kind]:
        found = document.get("schema_version")
        if found not in UPGRADES[kind]:
            raise ValueError(f"{path}: no upgrade from {kind} schema_version {found!r}; update these skills")
        document = UPGRADES[kind][found](document)
        steps.append({"file": str(path), "from": found, "to": document["schema_version"]})
    return document, steps


def tracked(root, path):
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch", "--", str(path)], capture_output=True)
    return listed.returncode == 0


def left_behind(root):
    """Files in the legacy folders that no current skill reads. They are reported, not touched."""
    paths = []
    for name in LEGACY_DIRS:
        folder = root / name
        if folder.is_dir():
            paths += [str(path) for path in sorted(folder.iterdir()) if path.name != FILES["discovery"]]
    return paths


def migrate(root, dry_run=False):
    state = root / STATE_DIR
    summary = {"state": str(state), "dry_run": dry_run, "moved": [], "removed_duplicates": [], "upgraded": [],
               "left": left_behind(root)}
    found = {}
    legacy = next(iter(legacy_files(root)), None)
    if legacy is not None:
        found["discovery"] = (legacy, load_saved(legacy))
    for kind in FILES:
        current = state_path(root, kind)
        if kind not in found and current.is_file():
            document = load_saved(current)
            if document.get("schema_version") != CURRENT[kind]:
                found[kind] = (current, document)

    plans = {}
    for kind, (path, document) in found.items():
        upgraded, steps = upgrade(kind, document, path)
        current = state_path(root, kind)
        duplicate = path != current and current.is_file()
        if duplicate:
            # Compare both copies at the current schema; the one kept may be older too.
            kept = load_saved(current)
            kept_upgraded, kept_steps = upgrade(kind, kept, current)
            if kept_upgraded != upgraded:
                raise ValueError(f"{path} and {current} both exist and differ; reconcile them, then run state.py migrate again")
            document, steps = kept, kept_steps
        plans[kind] = (path, document, upgraded, steps, duplicate)
    final = {}
    for kind in FILES:
        if kind in plans:
            final[kind] = plans[kind][2]
        elif state_path(root, kind).is_file():
            final[kind] = load_saved(state_path(root, kind))
    if "discovery" in final:
        check_discovery(final["discovery"])

    for kind, (path, original, upgraded, steps, duplicate) in plans.items():
        current = state_path(root, kind)
        if duplicate:
            summary["removed_duplicates"].append(str(path))
            if not dry_run and tracked(root, path):
                subprocess.run(["git", "-C", str(root), "rm", "-q", "--", str(path)], check=True, capture_output=True)
            elif not dry_run:
                path.unlink()
            path = current
        summary["upgraded"] += steps
        content = path.read_bytes() if upgraded == original else (json.dumps(upgraded, indent=2) + "\n").encode()
        if path == current:
            if not dry_run:
                current.write_bytes(content)
            continue
        summary["moved"].append([str(path), str(current)])
        if dry_run:
            continue
        state.mkdir(exist_ok=True)
        if tracked(root, path):
            subprocess.run(["git", "-C", str(root), "mv", "--", str(path), str(current)], check=True, capture_output=True)
        else:
            path.rename(current)
        current.write_bytes(content)
    if not dry_run:
        for name in LEGACY_DIRS:
            folder = root / name
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        if state_path(root, "discovery").is_file():
            check(root)
    summary["changed"] = any(summary[key] for key in ("moved", "removed_duplicates", "upgraded"))
    return summary


def main():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", help="repository holding .nthplusio-skills/; defaults to the working directory's Git repository")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check", parents=[common], help="validate saved state")
    checking.add_argument("scope", nargs="?", choices=tuple(FILES))
    resolving = commands.add_parser("resolve", parents=[common], help="print one harness's saved facts")
    resolving.add_argument("--harness", required=True, help="saved harness key, or its slug")
    migrating = commands.add_parser("migrate", parents=[common], help="move and upgrade state saved by earlier versions")
    migrating.add_argument("--dry-run", action="store_true", help="report the changes without writing them")
    seeding = commands.add_parser("seed", parents=[common], help="copy a registry entry into discovery.json and check its fingerprint")
    seeding.add_argument("--harness", required=True, help="registry harness name, or its slug")
    seeding.add_argument("--force", action="store_true", help="replace an entry the repository already has")
    asking = commands.add_parser("due", parents=[common], help="say whether a harness needs a new evaluation")
    asking.add_argument("--harness", required=True, help="saved harness key, or its slug")
    asking.add_argument("--max-age-days", type=int, help="override the discovery.max_age_days setting; 0 turns the age rule off")
    stamping = commands.add_parser("stamp", parents=[common], help="record a finished evaluation")
    stamping.add_argument("--harness", required=True, help="saved harness key, or its slug")
    commands.add_parser("adapters", parents=[common], help="list the harnesses each installed skill ships a file for")
    exporting = commands.add_parser("export", parents=[common], help="write the local entry back to the registry")
    exporting.add_argument("--harness", required=True, help="saved harness key, or its slug")
    args = parser.parse_args()
    try:
        root = repository_root(args.root)
        if args.command == "check":
            print("\n".join(check(root)))
        elif args.command == "resolve":
            print(json.dumps(resolve(root, args.harness), indent=2))
        elif args.command == "seed":
            print("\n".join(seed(root, args.harness, args.force)))
        elif args.command == "due":
            print("\n".join(due(root, args.harness, args.max_age_days)))
        elif args.command == "stamp":
            print("\n".join(stamp(root, args.harness)))
        elif args.command == "adapters":
            print(json.dumps(coverage(root), indent=2))
        elif args.command == "export":
            print("\n".join(export(root, args.harness)))
        else:
            print(json.dumps(migrate(root, args.dry_run), indent=2))
    except KeyError as error:
        parser.exit(1, f"FAIL: {with_owner(f'missing field {error}')}\n")
    except (OSError, ValueError, TypeError, AttributeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"FAIL: {with_owner(error)}\n")


if __name__ == "__main__":
    main()
