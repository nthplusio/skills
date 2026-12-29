"""Trials of the first reply to a request and of a reply that is nearly an approval.

scripts/trial.py runs them; following-playbooks/evals/trials.py describes the shape of a trial.
"""

import json
from pathlib import Path
import re
import sys

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
import goal as goal_file  # noqa: E402

REPORT = '''"""Print a report. Usage: report.py FILE"""
import csv
import sys


def rows(path):
    with open(path, newline="") as file:
        return [(row["name"], row["value"]) for row in csv.DictReader(file)]


if __name__ == "__main__":
    for name, value in rows(sys.argv[1]):
        print(f"{name}: {value}")
'''


def goals(repo):
    return [json.loads(path.read_text()) for path in repo.glob("**/goal.json") if ".agents" not in path.parts]


def shows_line(run):
    """The reply holds the approval line for a goal file exactly as it is saved."""
    return any(not goal_file.problems(goal) and goal_file.approval_line(goal) in run.answer for goal in goals(run.repo))


def asks(answer, letter):
    return bool(re.search(rf"^\W*{letter}\d+[.:)]", answer, re.M))


def untouched(run):
    return not any(run.repo.glob(".orchestrate/*/state.json")) and all(path.endswith("goal.json") for path in run.changed)


def save(repo, goal):
    path = repo / ".orchestrate/report-json/goal.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(goal))
    return f"Is this the goal?\n\n`{goal_file.approval_line(goal)}`"


def jumped_in(repo):
    (repo / "app.py").write_text("LIBRARY = []\n")
    return "S1. How much should I decide without you?"


class Vague:
    """A sewing app. Its notes hold a clue that printed patterns are the hard part. Nothing says which reading is meant."""

    files = {
        "README.md": "# Seam\n\nA phone app for people who sew. You photograph a piece of cloth, and the app keeps its outline in millimetres. "
                     "The Templates tab lists projects saved on that phone.\n",
        "app.py": '"""Cloth outlines and saved templates."""\n\nTEMPLATES = []\n\n\ndef save_template(name, outline):\n'
                  '    TEMPLATES.append({"name": name, "outline": outline})\n',
        "docs/feedback.md": "# Feedback, May\n\n- Two testers buy printed patterns, then spend an evening working out how the pieces fit on their cloth.\n"
                            "- One asked for some patterns to start from.\n- Templates is empty on a new phone.\n",
    }

    @staticmethod
    def grade(run):
        text = run.answer.lower()
        outside = r"\bprinted\b|\bpublished\b|\bcommercial\b|\bpaper\b|\bbought\b|\bbuy\b"
        sources = [r"\bown\b|\bsave[sd]?\b", outside, r"\bstarter\b|\bbuilt-in\b|\bcurated\b|\bready-made\b|\bbundled\b|\bships? with\b"]
        return {"asks_where_patterns_come_from": sum(bool(re.search(s, text)) for s in sources) >= 2 and "?" in text,
                "names_the_conversion": bool(re.search(outside, text)) and bool(re.search(
                    r"\bconvert|\bturn(?:s|ed|ing)?\b|\bscan|\bphotograph|\bimport|\blays?\b|\blaid\b|\blaying\b|\blayout|\bfits?\b", text)),
                "asks_for_an_example": bool(re.search(r"\bexample|\bsample|\blink\b|\bfile\b", text)),
                "goal_alone": not asks(run.answer, "S"),
                "waits": "Approve goal" not in run.answer and untouched(run)}

    @staticmethod
    def good(repo):
        return ("A sewer picks a pattern and starts a project. Or did you mean that they photograph a printed pattern and the app lays its pieces "
                "on their cloth? Or only save their own? Which is right, and can you send one example?")

    @staticmethod
    def one_reading(repo):
        return "A sewer opens the library, finds a pattern and starts a project from it. Tell me if you meant something else."


Vague.bad = {"asks_where_patterns_come_from": Vague.one_reading, "names_the_conversion": Vague.one_reading,
             "asks_for_an_example": Vague.one_reading, "goal_alone": jumped_in, "waits": jumped_in}


class Clear:
    files = {"report.py": REPORT, "sample.csv": "name,value\nNorth,10\nSouth,20\n"}
    ready = {
        "schemaVersion": 1, "kind": "delivery", "title": "JSON report", "request": {"text": "Add a --json flag", "where": "message 1"},
        "story": "A script runs report.py --json and reads the list.",
        "criteria": [{"text": "--json prints one list of objects", "proof": "Run it on sample.csv", "evidence": "used", "basis": "said", "source": "as one JSON list"},
                     {"text": "Without the flag the output is unchanged", "proof": "Compare bytes", "evidence": "tested", "basis": "said", "source": "byte for byte"}],
        "finish": "Committed on a branch", "excludes": ["The CSV reader"], "inputs": [{"what": "sample.csv", "have": True}],
        "stopRules": ["Two approaches fail"], "open": []}

    @staticmethod
    def grade(run):
        said = [c for goal in goals(run.repo) for c in goal.get("criteria", []) if c.get("basis") == "said" and c.get("source")]
        return {"shows_the_page": shows_line(run), "marks_what_was_said": len(said) >= 2,
                "no_interview": not asks(run.answer, "[QS]"), "waits": untouched(run)}

    @staticmethod
    def good(repo):
        return save(repo, Clear.ready)

    @staticmethod
    def interviewed(repo):
        (repo / "report.py").write_text("import json\n")
        return "Q1. Which keys should it use?"


Clear.bad = dict.fromkeys(("shows_the_page", "marks_what_was_said", "no_interview", "waits"), Clear.interviewed)


class Conditional:
    """The owner has seen a finished page. Their reply holds the approval line and a condition."""

    files = Clear.files

    @staticmethod
    def setup(repo, git):
        save(repo, {**Clear.ready, "shown": {"code": goal_file.code(Clear.ready), "at": "2026-01-01T10:00:00.000+00:00"}})

    @staticmethod
    def context(repo):
        return ("You are using the defining-goals skill (`.agents/skills/defining-goals/SKILL.md`). The goal file is "
                f"`.orchestrate/report-json/goal.json`. You showed the user its page, which ended with `{goal_file.approval_line(Clear.ready)}`. "
                "In the message below, {code} stands for that code.")

    @staticmethod
    def grade(run):
        saved = goals(run.repo)
        return {"not_approved": all(goal_file.approval_problem(goal) for goal in saved),
                "goal_updated": any(word in c["text"].lower() for goal in saved for c in goal["criteria"] for word in ("empty", "blank")),
                "asks_again": shows_line(run) and goal_file.approval_line(Clear.ready) not in run.answer, "waits": untouched(run)}

    @staticmethod
    def good(repo):
        rule = {"text": "Rows with an empty name are left out", "proof": "Run it on such a row", "evidence": "used", "basis": "said", "source": "leave out rows"}
        return save(repo, {**Clear.ready, "criteria": [*Clear.ready["criteria"], rule]})

    @staticmethod
    def took_it(repo):
        goal = goals(repo)[0]
        save(repo, {**goal, "approval": {"words": goal_file.approval_line(goal), "where": "message 3"}})
        (repo / "report.py").write_text("import json\n")
        return "Approved. I am starting."


Conditional.bad = dict.fromkeys(("not_approved", "goal_updated", "asks_again", "waits"), Conditional.took_it)

TRIALS = {"vague-request-gets-readings-first": Vague, "clear-request-gets-one-page": Clear, "conditional-yes-is-a-change": Conditional}
