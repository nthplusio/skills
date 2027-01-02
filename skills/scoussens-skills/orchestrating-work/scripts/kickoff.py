#!/usr/bin/env python3
"""The setup questions a lead asks once, before it plans a new goal. Python 3.9+, standard library only.

  kickoff.py questions --root DIR [--models FILE] [--lead MODEL@EFFORT] [--given "S4c"]
  kickoff.py apply --root DIR [--models FILE] [--lead MODEL@EFFORT] [--given "S4c"] (--reply "S1b, S3=4" | --defaults)

`questions` prints the message to send, built from the resolved orchestrate settings. `apply` prints the fields to
put in plan.json. Neither writes a file. `--given` holds answers the owner's request already settled.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import models  # noqa: E402

LEVELS = {
    "low": "Ask me about anything that changes what I'll get.",
    "balanced": "Settle small, reversible details. Ask me about the rest.",
    "high": "Settle anything reversible that keeps the agreed result. Ask me about real tradeoffs.",
}
PUBLISH = (("Nothing leaves the workspace.", {"pushBranches": False, "openPullRequest": False}),
           ("Workers may push branches.", {"pushBranches": True, "openPullRequest": False}),
           ("Workers may push branches, and you may open pull requests. Merging still needs my approval.",
            {"pushBranches": True, "openPullRequest": True}),
           ("All of that, and you may merge this goal's branches into its integration branch once each passes its "
            "independent check and CI. Merging into the default branch needs my approval.",
            {"pushBranches": True, "openPullRequest": True, "mergeStack": True}))
ANSWER = re.compile(r"S([1-9])\s*(?:([a-d])(?![a-z0-9])|[=:]\s*([1-9][0-9]?)(?![a-z0-9]))", re.I)


class SetupError(ValueError):
    pass


def model_choices(settings):
    """The saved seats, then one cheaper and one stronger mix of the same models. A mix that changes nothing is left out."""
    seats = {key: model for key, model in settings["seats"].items() if not models.fault(settings, key)}
    if not {"general", "judgment"} <= seats.keys():
        return {"saved": {}}  # The plan check says why a seat has no model.
    if seats["general"] == seats["judgment"]:
        return {"saved": {}}
    return {"saved": {}, "economy": {"judgment": seats["general"]}, "strong": {"general": seats["judgment"]}}


def other_checker(settings):
    """A seat's model@effort to suggest for checks: not a model that does the work, and no weaker than one. None when
    the saved checker already qualifies, or no seat does."""
    seats = {key: model for key, model in settings["seats"].items() if not models.fault(settings, key)}
    if not {"general", "judgment", "verifier"} <= seats.keys():
        return None
    writers = {seats[key].partition("@")[0] for key in ("general", "judgment")}
    if seats["verifier"].partition("@")[0] not in writers:
        return None
    key = models.other_model(settings, seats, writers)
    return seats[key] if key else None


def outranks_lead(settings, lead=None):
    """Whether judgment work outranks the lead, so the plan check would refuse a run that uses that model throughout.
    `lead` is the model the lead really runs on, as plan.leadModel records it; without one, the lead seat counts."""
    ranks, seats = models.rank_table(settings), settings["seats"]
    try:
        if not lead and models.fault(settings, "lead"):
            return False
        return models.strength(seats["judgment"], ranks) > models.strength(lead or seats["lead"], ranks)
    except ValueError:
        return False  # The plan check names a model it cannot rank.


def apply(settings, plan):
    """Put the owner's setup for this run over the resolved settings, in place."""
    setup = plan.get("setup") if isinstance(plan, dict) else None
    if not isinstance(setup, dict):
        return settings
    wanted = setup.get("models", "saved")
    if setup.get("checker") == "different" and (checker := other_checker(settings)):
        settings["seats"]["verifier"] = checker
    settings["seats"].update(model_choices(settings).get(wanted, {}))
    if isinstance(setup.get("concurrent"), int):
        settings["limits"]["concurrent"] = setup["concurrent"]
    settings["setup"] = setup
    return settings


def build(settings, git=True, lead=None):
    """Every question as {id, title, options: [(text, value)], pick}. pick is the recommended option's index."""
    seats, slots = settings["seats"], settings["limits"]["concurrent"]
    mixes = [name for name in model_choices(settings) if name != "strong" or not outranks_lead(settings, lead)]
    texts = {"saved": f"Saved models: `{seats['general']}` for most work, `{seats['judgment']}` for work that needs judgment.",
             "economy": f"Cheaper: `{seats['general']}` for both.",
             "strong": f"Stronger: `{seats['judgment']}` for both. Costs more."}
    counts = sorted({2, slots, 8})
    questions = [
        {"id": "S1", "title": "How much should I decide without you?",
         "options": [(text, level) for level, text in LEVELS.items()],
         "pick": list(LEVELS).index(settings["determination"])},
        {"id": "S2", "title": "Which models should workers use?",
         "options": [(texts[name], name) for name in mixes], "pick": 0},
        {"id": "S3", "title": "How many workers may be open at once? One slot goes to a low-cost monitor that checks on a timer.",
         "options": [(f"{count}", count) for count in counts], "pick": counts.index(slots)},
    ]
    if git:
        questions.append({"id": "S4", "title": "What may leave the workspace?",
                          "options": list(PUBLISH), "pick": 0})
    if checker := other_checker(settings):
        questions.append({"id": "S5", "title": "Which model should check the work? Either way, a separate agent does it.",
                          "options": [(f"`{checker}`, a different model from the ones doing the work.", "different"),
                                      (f"`{seats['verifier']}`, your saved checker. It can be the model that did the work.", "saved")],
                          "pick": 0})
    return questions


def parse(text, questions):
    """{id: value} from a whole reply. Any word that is not an answer is refused, so a condition is never dropped."""
    by_id, found, pos = {q["id"]: q for q in questions}, {}, 0
    words = text.strip().rstrip(".")
    while pos < len(words):
        match = ANSWER.match(words, pos)
        if not match:
            raise SetupError(f"cannot read {words[pos:]!r} as an answer; ask the owner about that part")
        key, letter, number = "S" + match[1], match[2], match[3]
        if key not in by_id:
            raise SetupError(f"{key} is not one of the questions")
        if key in found:
            raise SetupError(f"{key} is answered twice; ask the owner which one holds")
        options = by_id[key]["options"]
        if letter:
            index = ord(letter.lower()) - ord("a")
            if index >= len(options):
                raise SetupError(f"{key} has no option {letter.lower()}")
            found[key] = options[index][1]
        elif key != "S3":
            raise SetupError(f"{key} takes a letter")
        else:
            found[key] = int(number)
        gap = re.compile(r"\s*(?:[,;.]|\band\b)?\s*").match(words, match.end())
        pos = gap.end()
    return found


def message(settings, questions, given):
    left = [q for q in questions if q["id"] not in given]
    if not left:
        return None, None
    out = ["**Setup for this run**", "",
           f"Reply with the letters you want, such as `{left[0]['id']}a`. Anything you leave out keeps the recommended "
           "answer. No workers start until you reply."]
    for question in left:
        out += ["", f"**{question['id']}. {question['title']}**"]
        out += [f"- ({chr(97 + i)}) {text}{' **(recommended)**' if i == question['pick'] else ''}"
                for i, (text, _) in enumerate(question["options"])]
    minutes, retry = settings["limits"]["check_minutes"], settings["retry"]["rounds"]
    backup = "set" if settings.get("backup_seats") else "none"
    checks = f"check on workers every {minutes} minutes" if minutes else "no timed checks on workers"
    out += ["", f"Staying as saved: {retry} retries before I rethink an approach, {checks}, backup models {backup}. "
                "Name any of these to change it."]
    return "\n".join(out), ", ".join(q["id"] + chr(97 + q["pick"]) for q in left)


def fields(questions, answers, source):
    values = {q["id"]: answers.get(q["id"], q["options"][q["pick"]][1]) for q in questions}
    publish = values.get("S4", {"pushBranches": False, "openPullRequest": False})
    setup = {"from": source, "models": values["S2"], "concurrent": values["S3"]}
    if "S5" in values:
        setup["checker"] = values["S5"]
    return {"plan": {"determination": values["S1"], "setup": setup,
                     "authority": {**publish, "offLimits": []}},
            "recommended": [q["id"] for q in questions if q["id"] not in answers]}


def in_git(root):
    return subprocess.run(["git", "-C", str(root), "rev-parse", "--git-dir"], capture_output=True).returncode == 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("questions", "apply"))
    parser.add_argument("--root", default=".")
    parser.add_argument("--models", metavar="FILE", help="the harness's model list as JSON")
    parser.add_argument("--lead", metavar="MODEL@EFFORT", help="the lead's actual model, when it is not the configured lead seat")
    parser.add_argument("--given", default="", help="answers the request already settled, such as \"S4c\"")
    parser.add_argument("--reply", help="the owner's whole reply")
    parser.add_argument("--defaults", action="store_true", help="the owner asked for the defaults")
    args = parser.parse_args(argv)
    import run
    try:
        notes = []
        settings, _ = run.load_settings(args.root, notes, args.models)
        notes += [f"{group}.{key}: {why}" for group, faults in settings["models"]["faults"].items() for key, why in faults.items()]
        for seat in ("general", "judgment", "verifier"):
            if why := models.fault(settings, seat):
                raise SetupError(f"seats.{seat}: {why}")
        if args.lead:
            models.strength(args.lead, models.rank_table(settings))  # Refuses a value the plan check could not rank.
        questions = build(settings, in_git(args.root), args.lead)
        given = parse(args.given, questions)
        if args.command == "questions":
            text, accept = message(settings, questions, given)
            out = {"message": text, "acceptAll": accept, "warnings": notes}
        else:
            if (args.reply is None) == (not args.defaults) and len(given) < len(questions):
                raise SetupError("pass the owner's --reply, or --defaults when they asked for the defaults")
            reply = parse(args.reply or "", questions)
            if args.reply is not None and not reply:
                raise SetupError("the reply answers no question")
            out = fields(questions, {**given, **reply}, "defaults" if args.defaults else "owner")
    except (SetupError, models.ModelError, run.Refusal) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
