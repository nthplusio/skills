#!/usr/bin/env python3
"""Resolve one skill's settings from the repository and personal config files. Stdlib only. Read-only.

  skills_config.py get <section> --declaration FILE [--root DIR] [--config PATH] [--personal FILE]
  skills_config.py check --declaration FILE [--declaration FILE ...] [--root DIR] [--config PATH] [--personal FILE]

Layers, lowest first: declaration defaults < personal `sections` < repository `sections`
< personal `repositories[].sections` entries whose `match` fits this repository.
Objects merge by key. Scalars and lists replace. null drops lower layers and restores the default.
A key the declaration marks `renamedFrom` also reads its old name, and `renamed` lists each one to rename.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

REPOSITORY_FILE = ".nthplusio-skills/config.json"
TARGETED = "personal:repository"
MISSING = object()
SCHEMA_KEYS = {"type", "enum", "default", "properties", "additionalProperties", "items", "file", "question", "renamedFrom"}
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int}
SECRET = re.compile(r"(sk-[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|xox[abp]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY)")
SECRET_KEY = re.compile(r"(token|secret|password|api_?key)$", re.I)


def normalize_remote(url):
    """git@github.com:Owner/Name.git and https://x@github.com/Owner/Name both become github.com/owner/name."""
    url = re.sub(r"^[a-z+]+://", "", url.strip())
    url = re.sub(r"^[^@/]+@", "", url)
    url = url.replace(":", "/", 1) if re.match(r"^[^/]+:[^/0-9]", url) else url
    return re.sub(r"(\.git)?/*$", "", url).lower()


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def personal_path(given=None):
    if given:
        return Path(given).expanduser()
    if os.environ.get("NTHPLUSIO_SKILLS_CONFIG"):
        return Path(os.environ["NTHPLUSIO_SKILLS_CONFIG"]).expanduser()
    return Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "nthplusio-skills" / "config.json"


def repository_path(root, config=None):
    """The repository file: the standard path, or an explicit repository-relative one that must exist."""
    raw = root / (config or REPOSITORY_FILE)
    path = raw.resolve()
    if config is not None and (Path(config).is_absolute() or not path.is_relative_to(root) or not path.is_file()):
        raise ValueError(f"missing or outside-repository config file: {config}")
    if (raw.exists() or raw.is_symlink()) and not path.is_relative_to(root):
        raise ValueError(f"outside-repository config file: {config or REPOSITORY_FILE} points to {path}")
    return path


def load(path, label, personal=False):
    if not path.is_file():
        return None
    data = json.loads(path.read_text())
    allowed = {"schema_version", "sections", *(("repositories",) if personal else ())}
    if not isinstance(data, dict) or data.keys() - allowed:
        raise ValueError(f"{label} {path}: expected an object with only {', '.join(sorted(allowed))}")
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError(f"{label} {path}: schema_version must be 1")
    if not isinstance(data.get("sections", {}), dict) or not isinstance(data.get("repositories", []), list):
        raise ValueError(f"{label} {path}: sections must be an object and repositories a list")
    for index, entry in enumerate(data.get("repositories", [])):
        where = f"{label} {path}: repositories[{index}]"
        if not isinstance(entry, dict) or entry.keys() - {"match", "sections"} or not isinstance(entry.get("sections", {}), dict):
            raise ValueError(f"{where}: expected an object with only match and sections")
        match = entry.get("match")
        if not isinstance(match, dict) or not match or match.keys() - {"remote", "path"}:
            raise ValueError(f"{where}.match: expected remote, path or both")
        if any(not isinstance(value, str) or not value for value in match.values()):
            raise ValueError(f"{where}.match: match values must be strings")
    return data


def load_declaration(path, check_guide=False):
    declared = json.loads(Path(path).read_text())
    if not isinstance(declared, dict) or declared.keys() - {"section", "version", "guide", "shared", "repositoryOnly", "properties"} \
            or not isinstance(declared.get("section"), str) or type(declared.get("version")) is not int \
            or not isinstance(declared.get("properties"), dict):
        raise ValueError(f"declaration {path}: expected section, version, properties and an optional guide")
    if type(declared.get("shared", False)) is not bool:
        raise ValueError(f"declaration {path}: shared must be true or false")
    if type(declared.get("repositoryOnly", False)) is not bool:
        raise ValueError(f"declaration {path}: repositoryOnly must be true or false")
    # The guide is the owning skill's interview guidance, a path from the skill folder that holds config/.
    # Only setup reads it, so only `check` requires it; a missing guide must not stop a skill reading settings.
    skill = Path(path).resolve().parents[1]
    guide = declared.get("guide")
    if check_guide and guide is not None and (not isinstance(guide, str) or Path(guide).is_absolute()
                              or not (skill / guide).resolve().is_relative_to(skill) or not (skill / guide).is_file()):
        raise ValueError(f"declaration {path}: guide must name a file inside its skill folder: {guide}")

    def walk(schema, where):
        if not isinstance(schema, dict) or schema.keys() - SCHEMA_KEYS or schema.get("type", "object") not in TYPES:
            raise ValueError(f"declaration {path}: {where} uses keys outside {', '.join(sorted(SCHEMA_KEYS))}")
        properties = schema.get("properties", {})
        for key, sub in properties.items():
            walk(sub, f"{where}.{key}")
            old = sub.get("renamedFrom")
            if old is not None and (not isinstance(old, str) or not old or old in properties
                                    or [s.get("renamedFrom") for s in properties.values()].count(old) > 1):
                raise ValueError(f"declaration {path}: {where}.{key}.renamedFrom must name one old key no other "
                                 "key here uses")
        for key in ("additionalProperties", "items"):
            if isinstance(schema.get(key), dict):
                walk(schema[key], f"{where}.{key}")
    walk({"type": "object", "properties": declared["properties"]}, declared["section"])
    return declared


def matches(match, root, remote):
    """`load` already checked the shape."""
    if "remote" in match and (remote is None or normalize_remote(match["remote"]) != remote):
        return False
    return "path" not in match or Path(match["path"]).expanduser().resolve() == root


def validate(value, schema, where, root):
    """Shape only. The owning skill checks meaning, such as rules that tie two keys together."""
    if value is None:
        return
    kind = schema.get("type")
    if kind and (not isinstance(value, TYPES[kind]) or (kind == "integer" and isinstance(value, bool))):
        raise ValueError(f"{where}: expected {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{where}: expected one of {', '.join(map(str, schema['enum']))}")
    if isinstance(value, str):
        if SECRET.search(value) or (value and SECRET_KEY.search(where.rsplit(".", 1)[-1])):
            raise ValueError(f"{where}: looks like a secret; name an environment variable or connection instead")
        if schema.get("file"):
            path = (root / value).resolve()
            if not value or Path(value).is_absolute() or not path.is_relative_to(root) or not path.is_file():
                raise ValueError(f"{where}: missing or outside-repository file: {value}")
    if isinstance(value, dict):
        properties, extra = schema.get("properties"), schema.get("additionalProperties")
        for key, item in value.items():
            if "." in key:
                raise ValueError(f"{where}.{key}: a key must not contain a dot")
            if properties is not None and key in properties:
                validate(item, properties[key], f"{where}.{key}", root)
            elif isinstance(extra, dict):
                validate(item, extra, f"{where}.{key}", root)
            elif properties is not None:
                raise ValueError(f"{where}.{key}: unknown key")
    if isinstance(value, list):
        for index, item in enumerate(value):
            validate(item, schema.get("items", {}), f"{where}[{index}]", root)


def rename(value, schema, where, layer, renamed, path=""):
    """`value` with each key read under its old `renamedFrom` name moved to its current name, recorded in
    `renamed`. A layer that sets both names is an error, since neither one can win silently."""
    if not isinstance(value, dict):
        return value
    properties = schema.get("properties") or {}
    old = {sub["renamedFrom"]: key for key, sub in properties.items() if "renamedFrom" in sub}
    out = {}
    for key, item in value.items():
        new = old.get(key, key)
        if new != key:
            if new in value:
                raise ValueError(f"{where}.{key}: set only {join(path, new)}; {key} is its old name")
            renamed.append({"layer": layer, "from": join(path, key), "to": join(path, new)})
        out[new] = rename(item, properties.get(new) or {}, f"{where}.{key}", layer, renamed, join(path, new))
    return out


def defaults(schema):
    if "default" in schema:
        return copy.deepcopy(schema["default"])
    if schema.get("type") == "object" and "properties" in schema:
        found = {key: defaults(sub) for key, sub in schema["properties"].items()}
        return {key: value for key, value in found.items() if value is not None} or None
    return None


def join(path, key):
    return f"{path}.{key}" if path else key


def drop(sources, path):
    for key in [k for k in sources if k == path or k.startswith(path + ".")]:
        del sources[key]


def mark(value, layer, sources, path):
    if isinstance(value, dict) and value:
        for key, item in value.items():
            mark(item, layer, sources, join(path, key))
    else:
        sources[path] = layer


def merge(base, over, layer, sources, default, touched, path=""):
    out = dict(base)
    for key, value in over.items():
        here = join(path, key)
        fallback = default.get(key) if isinstance(default, dict) else None
        if value is None:
            drop(sources, here)
            out.pop(key, None)
            touched.append(here)
            if fallback is not None:
                out[key] = copy.deepcopy(fallback)
                mark(fallback, "default", sources, here)
        elif isinstance(value, dict) and isinstance(out.get(key), dict):
            if value:
                sources.pop(here, None)
            out[key] = merge(out[key], value, layer, sources, fallback, touched, here)
        else:
            drop(sources, here)
            out[key] = copy.deepcopy(value)
            mark(value, layer, sources, here)
            touched.append(here)
    return out


def at(value, path):
    """The value at a dotted path, or MISSING. Keys cannot contain dots, so the path is unambiguous."""
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return MISSING
        value = value[part]
    return value


def pointed(value, schema, found):
    """Repository files the values name, from keys the declaration marks `file`."""
    if isinstance(value, dict):
        for key, item in value.items():
            sub = schema.get("properties", {}).get(key) or schema.get("additionalProperties") or {}
            pointed(item, sub if isinstance(sub, dict) else {}, found)
    elif isinstance(value, list):
        for item in value:
            pointed(item, schema.get("items", {}), found)
    elif isinstance(value, str) and schema.get("file"):
        found.append(value)
    return found


def resolve(root, section, declaration, personal=None, config=None, strict=False):
    """A `shared` section, which several skills read from their own copies of its declaration, may gain keys
    before every copy knows them. Outside `strict` mode its unknown top-level keys are left out and listed in
    `ignored`, so an older consumer keeps working; `check` runs strict, so a typo still fails setup."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"repository root does not exist: {root}")
    declared = load_declaration(declaration)
    if declared["section"] != section:
        raise ValueError(f"{declaration}: declares {declared['section']}, not {section}")
    schema = {"type": "object", "properties": declared["properties"]}
    mine, shared_path = personal_path(personal), repository_path(root, config)
    private = None if declared.get("repositoryOnly") else load(mine, "personal config", personal=True)
    shared = load(shared_path, "repository config")
    # Read the remote only when a personal entry could need it, so resolving runs no command otherwise.
    origin = git(root, "remote", "get-url", "origin") if private and private.get("repositories") else None
    remote = normalize_remote(origin) if origin else None
    base = defaults(schema) or {}
    layers = []
    if private:
        layers.append(("personal", mine, private.get("sections", {}).get(section)))
    if shared:
        layers.append(("repository", shared_path, shared.get("sections", {}).get(section)))
    if private:
        for index, entry in enumerate(private.get("repositories", [])):
            if matches(entry.get("match"), root, remote):
                layers.append((f"{TARGETED}[{index}]", mine, entry.get("sections", {}).get(section)))
    sources, used, overrides, ignored, renamed = {}, [], set(), [], []
    mark(base, "default", sources, "")
    sources.pop("", None)
    values = base
    for name, path, data in layers:
        if data is None:
            continue
        data = rename(data, schema, f"{name} {section}", name, renamed)
        if declared.get("shared") and not strict and isinstance(data, dict):
            unknown = sorted(data.keys() - schema["properties"].keys())
            ignored += [{"layer": name, "key": key} for key in unknown]
            data = {k: v for k, v in data.items() if k not in unknown}
        validate(data, schema, f"{name} {section}", root)
        before, previous, touched = dict(sources), values, []
        values = merge(values, data, name, sources, base, touched)
        used.append({"layer": name, "file": str(path)})
        if name.startswith(TARGETED):
            # An override replaced or cleared a value the repository set, and changed it.
            overrides.update(p for p in touched if at(previous, p) != at(values, p)
                             and any(layer == "repository" and (k == p or k.startswith(p + ".") or p.startswith(k + "."))
                                     for k, layer in before.items()))
    files = sorted(set(pointed(values, schema, [])))
    inputs = {"values": values, **{f"repository/{f}": (root / f).read_text() for f in files}}
    return {
        "section": section, "version": declared["version"],
        "repository": {"root": str(root), "remote": remote},
        "config": str(shared_path) if shared else None,
        "values": values, "sources": sources, "layers": used,
        "personal_overrides": sorted(overrides), "files": files, "ignored": ignored, "renamed": renamed,
        "revision": hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest(),
    }


def uncommitted(root, paths):
    """Repository files among `paths` that Git has no committed copy of: untracked, ignored, added or
    changed. Other clones and CI run without them. None when Git cannot tell."""
    root = Path(root).resolve()
    names = list(dict.fromkeys(str((root / p).resolve().relative_to(root)) for p in paths
                               if p and (root / p).resolve().is_relative_to(root)))
    if not names:
        return []
    top = git(root, "rev-parse", "--show-toplevel")
    status = top and git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching", "--", *names)
    if status is None or top is None:
        return None
    entries = [e[3:] for e in status.split("\0") if len(e) > 3 and e[2] == " "]
    found = {str((Path(top.strip()) / e).resolve().relative_to(root)) for e in entries}
    return sorted(n for n in names if n in found)


def check(root, declarations, personal=None, config=None):
    """Resolve every declared section; list sections the files hold with no declaration at hand."""
    root = Path(root).resolve()
    checked = {}
    for path in declarations:
        section = load_declaration(path, check_guide=True)["section"]
        checked[section] = resolve(root, section, path, personal, config, strict=True)["revision"]
    present = set()
    private = load(personal_path(personal), "personal config", personal=True) or {}
    shared = load(repository_path(root, config), "repository config") or {}
    for data in (private, shared, *private.get("repositories", [])):
        present.update(data.get("sections", {}))
    return {"checked": checked, "unchecked": sorted(present - checked.keys())}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["get", "check"])
    parser.add_argument("section", nargs="?")
    parser.add_argument("--declaration", action="append", required=True)
    parser.add_argument("--root", default=".")
    parser.add_argument("--config", help="Repository-relative alternate repository config file")
    parser.add_argument("--personal", help="Personal config file; default $NTHPLUSIO_SKILLS_CONFIG or ~/.config/nthplusio-skills/config.json")
    args = parser.parse_args()
    try:
        if args.command == "check":
            result = check(args.root, args.declaration, args.personal, args.config)
        else:
            if not args.section or len(args.declaration) != 1:
                parser.error("get takes one section and one --declaration")
            result = resolve(args.root, args.section, args.declaration[0], args.personal, args.config)
            result["uncommitted"] = uncommitted(args.root, [result["config"] or "", *result["files"]])
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"Skills configuration error: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
