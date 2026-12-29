"""Read the harness facts harness-discovery saved in a repository.

harness-discovery owns this file. Skills install alone, so each skill that reads the facts by harness carries a
copy; harness-discovery's tests check that the copies match.
"""

import json
from pathlib import Path
import re

SAVED = ".nthplusio-skills/discovery.json"
SCHEMA_VERSION = 2


def slug(name):
    """`Claude Code` -> `claude-code`: the name callers use for files and flags."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def names(key, facts):
    """Every slug a harness answers to: its key and each name under `aliases`."""
    aliases = facts.get("aliases") if isinstance(facts, dict) else None
    return {slug(key), *(slug(alias) for alias in (aliases if isinstance(aliases, list) else []) if isinstance(alias, str))}


def find(harnesses, name):
    """The saved key that `name` means, by key, slug or alias, or None."""
    if not isinstance(harnesses, dict):
        return None
    if name in harnesses:
        return name
    found = [key for key, facts in harnesses.items() if slug(name) in names(key, facts)]
    return found[0] if len(found) == 1 else None


def check_version(found):
    if found == SCHEMA_VERSION:
        return
    if type(found) is int and found < SCHEMA_VERSION:
        raise ValueError(f"discovery schema {found} is older than {SCHEMA_VERSION}; run state.py migrate "
                         "in harness-discovery")
    raise ValueError(f"unsupported discovery schema {found!r}; update these skills")


def load(root):
    """The facts saved in the repository at root, or None when there are none. A ValueError says why saved facts
    cannot be used and what to run."""
    try:
        saved = json.loads((Path(root) / SAVED).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        raise ValueError(f"{SAVED} is not valid JSON; repair it with harness-discovery") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"{SAVED} cannot be read ({type(error).__name__}); repair it with harness-discovery") from None
    if not isinstance(saved, dict) or not isinstance(saved.get("harnesses"), dict):
        raise ValueError(f"{SAVED} holds no harnesses; repair it with harness-discovery")
    try:
        check_version(saved.get("schema_version"))
    except ValueError as error:
        raise ValueError(f"{SAVED}: {error}") from None
    return saved
