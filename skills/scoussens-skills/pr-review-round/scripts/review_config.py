#!/usr/bin/env python3
"""Resolve repository review policy and bundled references without executing it.

  review_config.py [--root DIR] [--config PATH] [--personal FILE]   print the resolved review policy
  review_config.py migrate [--root DIR] [--config PATH]             move review.json (or an old-shape PATH) into the config shape

Settings come from the `review` and `tracker` sections that skills_config.py resolves from the
repository and personal config files. This script adds the review rules: decision kinds, the
level and approvals pairing, and how repository references combine with the bundled checklists.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

from skills_config import REPOSITORY_FILE, resolve as resolve_section, uncommitted as git_uncommitted


SKILL = Path(__file__).resolve().parents[1]
LEGACY = ".nthplusio-skills/review.json"
DECLARATIONS = {name: SKILL / "config" / f"{name}.section.json" for name in ("review", "tracker")}
DEFAULTS = ("conventions", "data-layer", "integration", "security", "verification")
LEVELS = ("assess", "review", "moderate", "major")
# Write decisions a review round settles once, at its start, instead of in a chat message per PR.
# Each kind governs the write actions it names: `auto` lets the round make them within its level,
# `ask` needs a one-PR grant first, and `never` refuses them. `auto` needs level review or above,
# and approvals too when `with_approvals` is set. Adding a kind is one entry here.
MODES = ("auto", "ask", "never")
KINDS = {
    "auto-merge-on-approval": {
        "default": "auto", "actions": ("enable-auto-merge",), "with_approvals": True,
        "question": "After the round approves a PR, should it turn on auto-merge so GitHub merges it once checks pass?"},
    "auto-merge-sweep": {
        "default": "auto", "actions": ("sweep-auto-merge",), "with_approvals": True,
        "question": "When someone already approved a PR at the head the round reviewed, the review found nothing "
                    "unresolved and auto-merge is off, should the round turn auto-merge on?"},
    # Bots and people are separate kinds, so a user can let the round dismiss a bot without letting it dismiss people.
    "dismiss-bot-review": {
        "default": "ask", "actions": ("dismiss-bot",), "with_approvals": False,
        "question": "After verifying at the head that every inline finding of a review bot's review is fixed or "
                    "overstated, may the round dismiss that bot's review? A dismissal can let an auto-merge PR merge."},
    "dismiss-human-review": {
        "default": "ask", "actions": ("dismiss-human",), "with_approvals": False,
        "question": "After verifying at the head that a person's review findings are fixed, may the round dismiss "
                    "that person's review? A dismissal can let an auto-merge PR merge."},
    # A PR the authenticated user authored, or last pushed under a last-push rule: the round cannot approve it.
    "own-pr-landing": {
        "default": "ask", "actions": ("land-own-pr",), "with_approvals": False,
        "question": "For a PR you authored or last pushed, which you cannot approve, may the round turn on auto-merge "
                    "or enqueue it when its required checks are green at the reviewed head, a review bot has reviewed "
                    "it, nobody requests changes and the round's assessment at that head has nothing unresolved? "
                    "GitHub still enforces any human approval the base requires."},
    # Its own action, so `never` here refuses only a carried approval and a fresh `approve` after review still works.
    "reapprove-base-only": {
        "default": "auto", "actions": ("reapprove",), "with_approvals": True,
        "question": "When GitHub dismisses the round's approval because the author merged the base branch, and the "
                    "new head adds nothing beyond those clean base merges, should the round approve it again?"},
    # Flake tickets come from the profile's `flakes` reference; a PR is requeued at most once.
    "requeue-flake": {
        "default": "ask", "actions": ("requeue",), "with_approvals": False,
        "question": "When the merge queue removes an approved PR for a failing check, and the failing test matches a "
                    "flake ticket in the review profile's flakes reference, may the round put it back in the queue "
                    "once? A second removal waits for a person."},
}


def supports(kind, level, approvals):
    """Whether a work level and approvals choice can run this kind without asking."""
    return level in LEVELS[1:] and (approvals is True or not KINDS[kind]["with_approvals"])


def absolute(root, names):
    """The resolver already checked these exist inside the repository."""
    return list(dict.fromkeys(str((root / name).resolve()) for name in names))


def resolve(root, config=None, personal=None):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"repository root does not exist: {root}")
    if config is None and (root / LEGACY).exists():
        raise ValueError(f"{LEGACY} is the old review profile; run `python3 {Path(__file__).resolve()} migrate "
                         f"--root {root}` to move it into {REPOSITORY_FILE}")
    review = resolve_section(root, "review", DECLARATIONS["review"], personal, config)
    tracker = resolve_section(root, "tracker", DECLARATIONS["tracker"], personal, config)
    values = review["values"]
    execution, round_ = values.get("execution", {}), values.get("round", {})
    level, approvals, policies = round_.get("level"), round_.get("approvals", False), round_.get("policies", {})
    if approvals and level in (None, "assess"):
        raise ValueError("round.approvals: true only with review, moderate or major")
    for kind, mode in policies.items():
        if kind not in KINDS:
            raise ValueError(f"round.policies.{kind}: unknown kind; expected " + ", ".join(KINDS))
        if mode == "auto" and level is not None and not supports(kind, level, approvals):
            raise ValueError(f"round.policies.{kind}: auto needs level review or above"
                             + (" with approvals" if KINDS[kind]["with_approvals"] else ""))
    overrides = values.get("references", {})
    if any(not name.strip() for name in overrides):
        raise ValueError("references: category names must not be blank")
    references, disabled = {}, []
    for name in dict.fromkeys((*DEFAULTS, *overrides)):
        override = overrides.get(name, {})
        mode = override.get("mode", "extend")
        selected = absolute(root, override.get("files", []))
        if mode == "disable":
            if selected:
                raise ValueError(f"references.{name}: disable accepts no files")
            disabled.append(name)
            continue
        if (mode == "replace" or name not in DEFAULTS) and not selected:
            raise ValueError(f"references.{name}: supply at least one file")
        if mode == "extend" and name in DEFAULTS:
            default = SKILL / "references" / "defaults" / f"{name}.md"
            if not default.is_file():
                raise ValueError(f"bundled reference missing: {default}; repair this skill installation")
            selected.insert(0, str(default))
        references[name] = selected
    result = {
        "profile": review["config"],
        "guidance": absolute(root, values.get("guidance", [])),
        "tracker": {"policy": absolute(root, tracker["values"].get("policy", []))},
        "execution": {"reviewers": execution.get("reviewers", "auto"), "policy": absolute(root, execution.get("policy", []))},
        "round": {"level": level, "approvals": approvals, "policies": policies},
        "references": references,
        "disabled": disabled,
        "personal_overrides": [f"{s['section']}.{key}" for s in (review, tracker) for key in s["personal_overrides"]],
        # Tracker keys this copy's declaration does not know yet: left out, not an error, so a newer skill can add them.
        "ignored": [f"{s['section']}.{item['key']} ({item['layer']})" for s in (review, tracker) for item in s["ignored"]],
        # Every key a personal layer set, overriding the repository or not, so a report can name them all.
        "personal_settings": [f"{s['section']}.{key}" for s in (review, tracker)
                              for key, layer in s["sources"].items() if layer.startswith("personal")],
        # The layer each value came from, so a caller can say "from your personal config" rather than "the profile".
        "sources": {"review": review["sources"], "tracker": tracker["sources"]},
        "personal": next((layer["file"] for s in (review, tracker) for layer in s["layers"]
                          if layer["layer"].startswith("personal")), None),
    }
    # Hash contents and logical paths, not installation-specific absolute paths.
    # Consumers use this revision to invalidate reused reviews after policy edits.
    inputs = {"profile": {"review": values, "tracker": tracker["values"]}}
    paths = [*result["guidance"], *result["tracker"]["policy"], *result["execution"]["policy"],
             *(path for selected in references.values() for path in selected)]
    defaults = SKILL / "references" / "defaults"
    for value in paths:
        path = Path(value)
        key = f"builtin/{path.name}" if path.is_relative_to(defaults) else f"repository/{path.relative_to(root)}"
        inputs[key] = path.read_text()
    result["revision"] = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    return result


def uncommitted(root, result):
    """The config file and referenced repository files that Git has no committed copy of: untracked,
    ignored, added or changed. Other clones and CI review without them. None when Git cannot tell."""
    root = Path(root).resolve()
    paths = [result["profile"] or "", *result["guidance"], *result["tracker"]["policy"],
             *result["execution"]["policy"], *(p for selected in result["references"].values() for p in selected)]
    return git_uncommitted(root, [p for p in paths if p and not Path(p).is_relative_to(SKILL)])


def migrate(root, config=None):
    """Move an old review profile into the config shape. Safe to rerun.

    Without --config it moves .nthplusio-skills/review.json into config.json. With it, the old-shape file at that
    path is rewritten in place. It validates without the personal file, whose problems are not the repository's."""
    root = Path(root).resolve()
    legacy, target = root / (config or LEGACY), root / (config or REPOSITORY_FILE)
    name = config or LEGACY
    old = json.loads(legacy.read_text()) if legacy.exists() else None
    if old is None or (config is not None and isinstance(old, dict) and "sections" in old):
        resolve(root, config, personal=os.devnull)
        return f"nothing to migrate: {name} is already in the config shape" if old else f"nothing to migrate: {name} does not exist"
    if not isinstance(old, dict) or old.get("schema_version") != 1:
        raise ValueError(f"{name}: expected schema_version 1")
    wanted = {key: value for key, value in (("review", {k: v for k, v in old.items() if k not in ("schema_version", "tracker")}),
                                            ("tracker", old.get("tracker"))) if value}
    previous = target.read_text() if target.exists() and target != legacy else None
    data = json.loads(previous) if previous else {"schema_version": 1}
    sections = data.setdefault("sections", {})
    different = [key for key, value in wanted.items() if key in sections and sections[key] != value]
    if different:
        raise ValueError(f"{REPOSITORY_FILE} already has different {' and '.join(different)} settings than {name}; "
                         f"merge them by hand, then delete {name}")
    sections.update(wanted)
    legacy_text = legacy.read_text()
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(data, indent=2) + "\n")
    if target != legacy:
        legacy.unlink()
    try:
        resolve(root, config, personal=os.devnull)
    except BaseException:
        legacy.write_text(legacy_text)
        if target != legacy:
            target.write_text(previous) if previous is not None else target.unlink()
        raise
    return f"moved {name} into the review and tracker sections of {config or REPOSITORY_FILE}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["resolve", "migrate"], default="resolve")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--config", help="Repository-relative alternate config file")
    parser.add_argument("--personal", help="Personal config file; default as skills_config.py")
    args = parser.parse_args()
    try:
        if args.command == "migrate":
            print(migrate(args.root, args.config))
            return
        result = resolve(args.root, args.config, args.personal)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Review configuration error: {error}\n")
    result["uncommitted"] = uncommitted(args.root, result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
