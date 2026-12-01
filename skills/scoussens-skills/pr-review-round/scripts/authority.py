#!/usr/bin/env python3
"""authority.py -- the round's write permissions, settled once at its start.

    authority.py questions [--root <repository>] [--answers <answers.json>]
    authority.py init --repo <owner/repo> --scope <scope.json> --answers <answers.json> [--root <repository>] --out <authority.json>
    authority.py show <authority.json>
    authority.py grant <authority.json> --pr N --action <action> --instruction "<the user's words>"

`questions` prints only what the review profile and the answers leave open, each with
its recommended answer. `answers.json` holds the user's answers:

    {"level": "review", "approvals": true, "policies": {"dismiss-bot-review": "auto"},
     "mode": "watch", "window": "4h", "instruction": "<their exact words>"}

Every key is optional. A missing answer falls back to the profile's `round` block, then
to the registry default (level assess, no approvals, each kind's default mode). `mode` is
how long the round runs, not a write: `once` (the default) is one pass, `settle` keeps
working until `queue.py --next` prints settled, and `watch` keeps working until `window`
ends, a duration such as `90m` or `4h` or an ISO 8601 end time, which `init` records as
`until`. `init`
writes an authority file for exactly the PRs in the scope file `queue.py --save-scope`
wrote, records where each value came from, and derives `actions` and `possible_landing`,
which the write helpers recompute and compare. `grant` adds one explicit write for one PR
when the user says yes mid-round; it never raises the level or overrides a `never` policy.
"""
import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ledger import GOVERNED, LEVELS, SEPARATE, check_authority, possible_landing, standing_actions
from review_config import KINDS, MODES, resolve, supports


# How long a round runs. Not a decision kind: it authorizes no write on a PR, only the
# event subscriptions or schedule a settle or watch round creates to wake itself.
RUN_MODES = {
    "once": "one pass, then report",
    "settle": "keep working until no scoped PR has an action left for the round, then report",
    "watch": "keep working until the window ends, then report",
}
# The answers each intake question takes, each with what it means, so the user can choose without the docs.
LEVEL_OPTIONS = {
    "assess": "read and report only; no writes on any PR",
    "review": "also post comment and request-changes reviews",
    "moderate": "also update branches and push small fixes",
    "major": "also hand larger fixes to a delegated agent",
}
APPROVAL_OPTIONS = {"yes": "approve PRs that pass review", "no": "never approve; report the verdict instead"}
POLICY_OPTIONS = {
    "auto": "the round makes this write on its own, within its level",
    "ask": "the round holds this write until you grant it for that PR",
    "never": "the round never makes this write",
}
MODE_OPTIONS = {**{mode: meaning for mode, meaning in RUN_MODES.items() if mode != "watch"},
                "watch": "keep working until an end time or for a duration you give, such as 4h, then report"}


def watch_until(window, now):
    """The watch window's end: a duration such as 90m or 4h from now, or an ISO 8601 time with a zone."""
    duration = re.fullmatch(r"(\d+)\s*([mh])", window.strip()) if isinstance(window, str) else None
    if duration:
        minutes = int(duration[1]) * (60 if duration[2] == "h" else 1)
        end = now + timedelta(minutes=minutes)
    else:
        try:
            end = datetime.fromisoformat(window.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            end = None
        if end is None or end.tzinfo is None:
            raise ValueError("answers.window: expected a duration such as 90m or 4h, or an ISO 8601 time with a zone")
    if end <= now:
        raise ValueError("answers.window: the watch window has already ended")
    return end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def profile_round(root):
    """The configured round defaults, the repository config path, and where each setting came from."""
    resolved = resolve(root)
    layers, overrides = resolved["sources"]["review"], resolved["personal_overrides"]

    def origin(key):
        # `profile` is the repository's committed file. A personal value is `personal-override` when it
        # replaced or cleared a committed one, which teammates running the same round do not get.
        # Overrides come first: a cleared value's layer is `default`, but the personal config chose it.
        key = f"round.{key}"
        if any(f"review.{key}" == o or f"review.{key}".startswith(o + ".") for o in overrides):
            return "personal-override"
        return "personal" if layers.get(key, "default").startswith("personal") else "profile"
    return resolved["round"], resolved["profile"], {
        "origin": origin, "personal": resolved["personal"], "personal_overrides": overrides,
        "personal_settings": resolved["personal_settings"]}


def validate_answers(answers):
    if not isinstance(answers, dict) or answers.keys() - {"level", "approvals", "policies", "mode", "window", "instruction"}:
        raise ValueError("answers: expected an object with only level, approvals, policies, mode, window and instruction")
    if "level" in answers and answers["level"] not in LEVELS:
        raise ValueError("answers.level: expected " + ", ".join(LEVELS))
    if "approvals" in answers and type(answers["approvals"]) is not bool:
        raise ValueError("answers.approvals: expected true or false")
    policies = answers.get("policies", {})
    if not isinstance(policies, dict) or policies.keys() - set(KINDS):
        raise ValueError("answers.policies: expected an object keyed by " + ", ".join(KINDS))
    if any(mode not in MODES for mode in policies.values()):
        raise ValueError("answers.policies: expected " + ", ".join(MODES))
    if "mode" in answers and answers["mode"] not in RUN_MODES:
        raise ValueError("answers.mode: expected " + ", ".join(RUN_MODES))
    if ("window" in answers) != (answers.get("mode") == "watch"):
        raise ValueError("answers.window: give a window with mode watch, and only then")
    if answers and not answers.get("instruction"):
        raise ValueError("answers.instruction: record the user's exact words")


def build(repo, prs, answers, round_, profile=None, now=None, config=None):
    """The authority record: each value from the answer, then the configured value, then the default.
    `config` is profile_round's third value; without it a configured value is labelled `profile`."""
    validate_answers(answers)
    config = config or {}
    origin = config.get("origin", lambda key: "profile")
    sources = {"policies": {}, "mode": "answer" if "mode" in answers else "default"}
    run = {"mode": answers.get("mode", "once")}
    if run["mode"] == "watch":
        run["until"] = watch_until(answers["window"], now or datetime.now(timezone.utc))
    if "level" in answers:
        level, sources["level"] = answers["level"], "answer"
    elif round_.get("level"):
        level, sources["level"] = round_["level"], origin("level")
    else:
        level, sources["level"] = "assess", "default"
    if "approvals" in answers:
        approvals, sources["approvals"] = answers["approvals"], "answer"
    elif round_.get("level") and level != "assess":
        approvals, sources["approvals"] = round_.get("approvals", False), origin("approvals")
    else:
        approvals, sources["approvals"] = False, "default"
    if approvals and level == "assess":
        raise ValueError("approvals need level review, moderate or major; assess makes no writes")
    policies = {}
    for kind, entry in KINDS.items():
        if kind in answers.get("policies", {}):
            mode, source = answers["policies"][kind], "answer"
            if mode == "auto" and not supports(kind, level, approvals):
                raise ValueError(f"{kind}: auto needs level review or above"
                                 + (" with approvals" if entry["with_approvals"] else "") + f"; the level is {level}"
                                 + (" with approvals" if approvals else " without approvals"))
        elif kind in round_.get("policies", {}):
            mode, source = round_["policies"][kind], origin(f"policies.{kind}")
        else:
            mode, source = entry["default"], "default"
        # A profile or default `auto` the chosen level cannot use asks instead.
        policies[kind] = "ask" if mode == "auto" and not supports(kind, level, approvals) else mode
        sources["policies"][kind] = source
    actions = standing_actions(level, approvals, policies)
    return {"version": 2, "repository": repo, "prs": prs, "level": level, "approvals": approvals,
            "policies": policies, **run, "sources": sources,
            "instruction": answers.get("instruction") or f"review profile {profile or '(none)'}: round defaults",
            "profile": profile, "personal": config.get("personal"),
            "personal_overrides": config.get("personal_overrides", []),
            "personal_settings": config.get("personal_settings", []), "actions": actions, "possible_landing": possible_landing(actions, []), "grants": []}


def grant(record, pr, action, instruction, at=None):
    if action not in SEPARATE:
        raise ValueError(f"grant covers {', '.join(SEPARATE)}; {action} comes from the level, so raise it with init")
    if pr not in record["prs"]:
        raise ValueError(f"#{pr} is not in this round's scope")
    kind = GOVERNED.get(action)
    if kind and record["policies"].get(kind) == "never":
        raise ValueError(f"the {kind} policy is never; change it with init before granting {action}")
    if not instruction:
        raise ValueError("record the user's exact words with --instruction")
    grants = [g for g in record["grants"] if (g["pr"], g["action"]) != (pr, action)]
    grants.append({"pr": pr, "action": action, "instruction": instruction,
                   "at": at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    updated = {**record, "grants": grants, "possible_landing": possible_landing(record["actions"], grants)}
    check_authority(updated, record["repository"], pr, action)
    return updated


SOURCE = {"answer": "your answer", "profile": "the review profile", "default": "the default",
          "personal": "your personal config", "personal-override": "your personal config, over the repository's value"}
MODE = {"auto": "yes, without asking", "ask": "ask me for each PR", "never": "never"}


def describe(record):
    path = {"profile": record["profile"], "personal": record.get("personal"), "personal-override": record.get("personal")}
    origin = lambda source: SOURCE[source] + (f" ({path[source]})" if path.get(source) else "")
    lines = [f"Repository {record['repository']}, PRs " + ", ".join(f"#{n}" for n in record["prs"]) + ".",
             f"Work level: {record['level']} (from {origin(record['sources']['level'])}).",
             f"Approvals: {'yes' if record['approvals'] else 'no'} (from {origin(record['sources']['approvals'])})."]
    for kind, mode in record["policies"].items():
        lines.append(f"{kind}: {MODE[mode]} (from {origin(record['sources']['policies'][kind])}). "
                     f"{KINDS[kind]['question']}")
    mode = record.get("mode", "once")  # files written before run modes ran once
    lines.append(f"Run mode: {mode}" + (f" until {record['until']}" if mode == "watch" else "")
                 + f", {RUN_MODES[mode]} (from {origin(record['sources'].get('mode', 'default'))}).")
    if mode != "once":
        lines.append("This choice lets the round subscribe to events on these PRs, or schedule its own wake-ups, "
                     "and it removes them when it stops. It authorizes no write on a PR.")
    if record.get("personal_overrides"):
        lines.append("Your personal config overrides the repository's committed settings for "
                     + ", ".join(record["personal_overrides"]) + ". Others running this round get the repository's values.")
    others = [key for key in record.get("personal_settings", []) if key not in record.get("personal_overrides", [])]
    if others:
        lines.append("Your personal config also sets " + ", ".join(others) + ", which the repository leaves unset.")
    lines.append("Writes allowed on every PR: " + (", ".join(record["actions"]) or "none") + ".")
    lines.append(f"Can a write make a PR merge: {'yes' if record['possible_landing'] else 'no'}.")
    lines += [f"Granted: {g['action']} on #{g['pr']} (\"{g['instruction']}\")." for g in record["grants"]]
    lines.append(f"Instruction: {record['instruction']}")
    return lines


def open_questions(round_, answers):
    """The questions neither the profile nor the answers settle, each with its allowed answers and their
    meanings, and its recommended answer."""
    validate_answers(answers)
    questions = []
    level = answers.get("level") or round_.get("level")
    approvals = answers.get("approvals", round_.get("approvals", False) if round_.get("level") else None)
    if not level:
        questions.append(("level", "How far should the round go?", LEVEL_OPTIONS, "review"))
    if approvals is None and level != "assess":
        questions.append(("approvals", "May the round approve PRs that pass review?", APPROVAL_OPTIONS, "no"))
    for kind, entry in KINDS.items():
        if kind in answers.get("policies", {}) or kind in round_.get("policies", {}):
            continue
        if level and approvals is not None and not supports(kind, level, approvals):
            continue  # this level cannot use auto, so the answer is moot: the write is asked for
        questions.append((kind, entry["question"], POLICY_OPTIONS, entry["default"]))
    if "mode" not in answers:
        questions.append(("mode", "How long should the round keep working?", MODE_OPTIONS, "once"))
    return questions


def read(path):
    return json.loads(Path(path).read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    ask = sub.add_parser("questions")
    ask.add_argument("--root", default=".")
    ask.add_argument("--answers", type=Path)
    init = sub.add_parser("init")
    init.add_argument("--repo", required=True)
    init.add_argument("--scope", type=Path, required=True)
    init.add_argument("--answers", type=Path, required=True)
    init.add_argument("--root", default=".")
    init.add_argument("--out", type=Path, required=True)
    show = sub.add_parser("show")
    show.add_argument("authority", type=Path)
    add = sub.add_parser("grant")
    add.add_argument("authority", type=Path)
    add.add_argument("--pr", type=int, required=True)
    add.add_argument("--action", required=True, choices=SEPARATE)
    add.add_argument("--instruction", required=True)
    args = parser.parse_args()
    try:
        if args.command == "questions":
            round_, profile, config = profile_round(args.root)
            questions = open_questions(round_, read(args.answers) if args.answers else {})
            for key, question, options, recommended in questions:
                print(f"{key}: {question} Recommended: {recommended}.")
                for value, meaning in options.items():
                    print(f"  - {value}: {meaning}")
            settled = ([("level", f"level {round_['level']}"),
                        ("approvals", f"approvals {'yes' if round_['approvals'] else 'no'}")] if round_["level"] else []) \
                + [(f"policies.{kind}", f"{kind} {mode}") for kind, mode in round_["policies"].items()]
            for mine, where in ((False, f"the review profile {profile}"), (True, f"your personal config {config['personal']}")):
                group = [text for key, text in settled if config["origin"](key).startswith("personal") == mine]
                if group:
                    print(f"From {where}: " + "; ".join(group) + ". Name any to change it.")
            if config["personal_overrides"]:
                print(f"Your personal config ({config['personal']}) overrides the repository for "
                      + ", ".join(config["personal_overrides"]) + ". Others running this round get the repository's values.")
            if not questions:
                print("No open questions.")
        elif args.command == "init":
            if args.out.exists():
                raise ValueError(f"{args.out} exists; add one-PR writes with grant, or write a new file")
            prs = read(args.scope)
            if not isinstance(prs, list) or not prs or any(type(n) is not int or n <= 0 for n in prs):
                raise ValueError(f"{args.scope}: expected the JSON list of PR numbers queue.py --save-scope writes")
            round_, profile, config = profile_round(args.root)
            record = build(args.repo, prs, read(args.answers), round_, profile, config=config)
            args.out.write_text(json.dumps(record, indent=2) + "\n")
            print("\n".join(describe(record)))
        elif args.command == "show":
            print("\n".join(describe(read(args.authority))))
        else:
            record = grant(read(args.authority), args.pr, args.action, args.instruction)
            args.authority.write_text(json.dumps(record, indent=2) + "\n")
            print(f"Granted {args.action} on #{args.pr}.")
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.exit(2, f"authority: {error}\n")


if __name__ == "__main__":
    main()
