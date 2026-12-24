"""Which model a seat means. Python 3.9+, standard library only.

A seat names a model family and an effort, such as `opus@high`. The family resolves to the highest version in the
list the harness prints now. A seat that names a version, such as `anthropic/claude-opus-5-5@high`, keeps it.
"""

import json
import re
from pathlib import Path

EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "persistent")
NUMBERED = re.compile(r"([a-z]*)(\d+(?:\.\d+)*)")


class ModelError(ValueError):
    pass


def parse(model):
    """(provider, words, version, date): `openai/gpt-6.3-astra` is openai, {gpt, astra}, (6, 3), ()."""
    provider, _, name = model.lower().rpartition("/")
    words, version, date = set(), [], []
    for token in filter(None, re.split(r"[^a-z0-9.]+", name)):
        numbered = NUMBERED.fullmatch(token)
        if not numbered:  # A plain word, or a size such as 550b.
            words.add(token)
            continue
        if numbered[1] not in ("", "v"):
            words.add(numbered[1])
        for part in numbered[2].split("."):  # A checkpoint date such as 20251001 is no minor version.
            (date if len(part) > 3 else version).append(int(part))
    return provider, frozenset(words), tuple(version), tuple(date)


def names_version(name):
    _, _, version, date = parse(name)
    return bool(version or date)


def newness(model):
    return parse(model)[2:]


def read_list(path):
    """{model ID: its efforts, empty when the list gives none} from the harness's own list."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = data["models"] if isinstance(data, dict) else data
        found = {row["id"]: list(row.get("efforts") or []) for row in rows if row.get("available", True)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise ModelError(f"cannot read the model list {path} ({type(err).__name__}); it needs "
                         '{"models": [{"id": "...", "efforts": ["..."]}]}')
    if not found:
        raise ModelError(f"the model list {path} offers no model")
    return found


def newest(name, offered):
    """(the highest version of a family, a warning or None)."""
    provider, words, _, _ = parse(name)
    # An alias such as claude-opus-latest never says which version ran.
    matches = [model for model in offered if words <= parse(model)[1] and provider in ("", parse(model)[0])
               and "latest" not in parse(model)[1]]
    listed = [model for model in matches if offered[model]] or matches  # A seat needs an effort.
    families = {parse(model)[:2] for model in listed}
    # `opus` means claude-opus, not a variant with more words such as claude-opus-fast.
    families = {(p, w) for p, w in families if not any(p == q and v < w for q, v in families)}
    if not families:
        raise ModelError(f"the harness offers no {name} model")
    if len(families) > 1:
        names = ", ".join(sorted(f"{p}/{'-'.join(sorted(w))}".lstrip("/") for p, w in families))
        raise ModelError(f"{name} matches more than one family ({names}); name one of them")
    family = families.pop()
    ranked = sorted((model for model in listed if parse(model)[:2] == family), key=newness)
    if len(ranked) > 1 and newness(ranked[-1]) == newness(ranked[-2]):
        raise ModelError(f"{ranked[-2]} and {ranked[-1]} are the same version; name the one to use")
    newer = [model for model in matches if parse(model)[:2] == family and newness(model) > newness(ranked[-1])]
    return ranked[-1], (f"{name} uses {ranked[-1]}; {max(newer, key=newness)} is newer, but the harness lists no efforts "
                        "for it") if newer else None


def choose(name, offered):
    if name in offered:
        family = [model for model in offered if parse(model)[:2] == parse(name)[:2] and names_version(name)]
        latest = max(family, key=newness, default=name)
        return name, (f"names {name}, but the harness offers {latest}; name the family instead of a version to follow "
                      "the latest") if newness(latest) > newness(name) else None
    if names_version(name):
        raise ModelError(f"the harness does not offer {name}; name a model from its list, or a family such as opus")
    return newest(name, offered)


def resolve(settings, offered=None, known=None):
    """Turn each seat's family into the model to launch, in place. Returns warnings.

    offered is the harness's list now. Without one, a family keeps the model `known` (an earlier result, from
    settings["models"]) chose for it. A seat that cannot resolve keeps its name and gives the reason in `faults`."""
    known = known or {}
    chosen, efforts, faults, notes = {}, {}, {"seats": {}, "backup_seats": {}}, []
    for group, problems in faults.items():
        for key, value in (settings.get(group) or {}).items():
            name, _, effort = value.partition("@")
            if not effort:
                continue  # The plan check says what the value lacks.
            try:
                if offered is not None:
                    model, note = choose(name, offered)
                    levels = offered[model]
                    if note:
                        notes.append(f"{group}.{key} {note}")
                else:
                    model = known.get("chosen", {}).get(name, name)
                    levels = known.get("efforts", {}).get(model, [])
                    if model == name and not names_version(name) and name not in known.get("efforts", {}):
                        if "/" not in name:
                            raise ModelError("this names a model family; save the harness's model list and pass it with "
                                             "--models to use the latest version")
                        notes.append(f"{group}.{key} names {name} without a version, and nothing checked that the harness "
                                     "offers it; pass the harness's model list with --models")
                if levels and effort not in levels:
                    raise ModelError(f"{model} does not offer effort {effort}; use one of {', '.join(levels)}")
            except ModelError as err:
                problems[key] = str(err)
                continue
            chosen[name], efforts[model] = model, levels
            settings[group][key] = f"{model}@{effort}"
    settings["models"] = {"chosen": chosen, "efforts": efforts, "faults": faults}
    return list(dict.fromkeys(notes))


def fault(settings, key, group="seats"):
    return settings.get("models", {}).get("faults", {}).get(group, {}).get(key)


def tier(model, ranks):
    """A model's rank: its own entry, else its family's, else `*`. ranks maps each entry to its rank."""
    if model in ranks:
        return ranks[model]
    provider, words, _, _ = parse(model)
    family = [name for name in ranks if name != "*" and parse(name)[1] <= words and parse(name)[0] in ("", provider)]
    if not family:
        return ranks.get("*")
    return ranks[max(family, key=lambda name: (len(parse(name)[1]), newness(name), ranks[name]))]


def rank_table(settings):
    return {name: rank for rank, group in enumerate(settings.get("model_ranks", [])) for name in group}


def strength(value, ranks):
    """(rank, effort) of a model@effort, to compare two seats."""
    model, _, effort = value.partition("@")
    rank = tier(model, ranks)
    if rank is None:
        raise ModelError(f"rank {model} in model_ranks and sync --refresh-settings")
    if effort not in EFFORTS:
        raise ModelError(f"cannot rank {value}; use one of {', '.join(EFFORTS)} for effort")
    return rank, EFFORTS.index(effort)


def other_model(settings, seats, writers):
    """The seat whose model is not a writer's and ranks at least as high as each of them, or None. The lowest such
    rank wins, because it is enough."""
    ranks = rank_table(settings)
    floor = [tier(model, ranks) for model in writers]
    if None in floor:
        return None
    found = []
    for key, value in seats.items():
        model = value.partition("@")[0]
        rank = tier(model, ranks)
        if model not in writers and rank is not None and rank >= max(floor):
            found.append((rank, key))
    return min(found, key=lambda pair: pair[0])[1] if found else None
