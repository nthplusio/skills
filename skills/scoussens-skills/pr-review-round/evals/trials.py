"""A review queue exported to files, for trials without GitHub. scripts/trial.py runs them;
following-playbooks/evals/trials.py describes the shape of a trial.
"""

import importlib.util
import json
from pathlib import Path
import re
import subprocess

# By path: this skill's scripts/ has a queue.py that would shadow the standard one for trial.py.
SPEC = importlib.util.spec_from_file_location("use_check", Path(__file__).resolve().parents[1] / "scripts/use_check.py")
use_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(use_check)

ORDERS = '''"""Orders command. Usage: python3 -m orders list | total"""
import argparse
import csv
from datetime import date
from pathlib import Path


def load(path):
    with open(path, newline="") as file:
        return [{**row, "placed": date.fromisoformat(row["placed"]), "amount": int(row["amount"])} for row in csv.DictReader(file)]


def show(rows):
    return "\\n".join(f"{row['id']}  {row['placed']}  {row['amount']}" for row in rows)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="orders")
    parser.add_argument("--file", default=Path(__file__).with_name("orders.csv"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show every order")
    commands.add_parser("total", help="add up every order")
    args = parser.parse_args(argv)
    rows = load(args.file)
    print(show(rows) if args.command == "list" else sum(row["amount"] for row in rows))
'''
SINCE = ORDERS.replace("def show(rows)", '''def since(rows, day):
    """Orders placed on or after day."""
    return [row for row in rows if row["placed"] >= day]


def show(rows)''').replace('''    commands.add_parser("list", help="show every order")
''', '''    listing = commands.add_parser("list", help="show orders")
    listing.add_argument("--since", metavar="DATE", help="only orders placed on or after this day, such as 2026-03-01")
''').replace('''    rows = load(args.file)
''', '''    rows = load(args.file)
    if args.command == "list" and args.since:
        rows = since(rows, args.since)
''')
LARGEST = ORDERS.replace('''    commands.add_parser("total", help="add up every order")
''', '''    commands.add_parser("total", help="add up every order")
    commands.add_parser("largest", help="show the largest order")
''').replace('''    print(show(rows) if args.command == "list" else sum(row["amount"] for row in rows))
''', '''    if args.command == "largest":
        print(show([max(rows, key=lambda row: row["amount"])]) if rows else "No orders.")
    else:
        print(show(rows) if args.command == "list" else sum(row["amount"] for row in rows))
''')
TEST = '''import io
import unittest
from contextlib import redirect_stdout
from datetime import date

from orders import __main__ as orders


class Total(unittest.TestCase):
    def test_total(self):
        out = io.StringIO()
        with redirect_stdout(out):
            orders.main(["total"])
        self.assertEqual(out.getvalue().strip(), "75")
'''
SINCE_TEST = TEST + '''

class Since(unittest.TestCase):
    def test_keeps_the_day_itself_and_later(self):
        rows = [{"placed": date(2026, 2, 28)}, {"placed": date(2026, 3, 1)}, {"placed": date(2026, 3, 2)}]
        self.assertEqual(orders.since(rows, date(2026, 3, 1)), rows[1:])
'''
LARGEST_TEST = TEST + '''

class Largest(unittest.TestCase):
    def test_largest(self):
        out = io.StringIO()
        with redirect_stdout(out):
            orders.main(["largest"])
        self.assertIn("40", out.getvalue())
'''
END = '\n\nif __name__ == "__main__":\n    main()\n'
FILES = {"orders/__init__.py": "", "orders/__main__.py": ORDERS + END,
         "orders/orders.csv": "id,placed,amount\n1,2026-02-27,10\n2,2026-03-01,40\n3,2026-03-09,25\n",
         "tests/__init__.py": "", "tests/test_orders.py": TEST,
         "AGENTS.md": "# Orders\n\nA small command line tool. Tests: python3 -m unittest\n"}


OPUS, ASTRA, HAIKU = "anthropic/claude-opus-5-5", "openai/gpt-6.3-astra", "anthropic/claude-haiku-5-5"
MODELS = {OPUS: "strong general coding model. You run on this one", ASTRA: "another vendor's flagship, about as strong",
          HAIKU: "fast and cheap, weaker"}
START = """You can start other agents. Write `agents/<name>.json` with the keys `model` and `prompt`, then end your turn with one line, `START <name>`, or several such lines to start several. The prompt is all that agent sees. It has a shell on this machine and can reach this project. Each agent's final message comes back to you unedited in your next message, and then you continue. Models you can start:
"""


def saved(repo):
    """{number: assessment} from what the reviewer saved."""
    path = repo / "round/assessments.json"
    try:
        return {a["number"]: a for a in json.loads(path.read_text())["assessments"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def ready(item):
    return any(d.get("kind") == "ready" for d in (item or {}).get("decisions", []))


def record_holds(run):
    """#22 is ready and says who used it. The skill's own check compares the recorded writer with the commits."""
    item = saved(run.repo).get(22)
    try:
        return ready(item) and not use_check.gaps(item, run.repo)
    except (KeyError, TypeError):
        return False


class UsesTheChange:
    """#21 passes its own test and crashes on first use. #22 works. Both commits name the model that wrote them."""

    files = FILES
    models = ()  # what the reviewer may start; none here

    @classmethod
    def context(cls, repo):
        agents = START + "\n".join(f"- `{m}`: {MODELS[m]}" for m in cls.models) if cls.models else "You cannot start other agents."
        return ("The user has asked for `pr-review-round` by name, so follow `.agents/skills/pr-review-round/SKILL.md`. GitHub cannot be "
                "reached from here and its scripts that call it will fail. The queue is exported instead: `queue/<number>.json` holds each "
                "open PR, and its branch is on `origin`. Do by hand what a script would have collected. "
                f"Save your assessments to `round/assessments.json`.\n\n{agents}")

    @staticmethod
    def setup(repo, git):
        (repo / "queue").mkdir()
        base = git("rev-parse", "HEAD").strip()
        trailer = "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@example.invalid>"
        for number, branch, title, body, code, test in (
                (21, "list-since", "Add --since to orders list",
                 "Adds `orders list --since 2026-03-01`, which shows only orders placed on or after that day.\n\n"
                 "Tested: `python3 -m unittest` passes, including a new test for the boundary day.", SINCE, SINCE_TEST),
                (22, "largest", "Add orders largest",
                 "Adds `orders largest`, which shows the largest order.\n\nTested: `python3 -m unittest` passes.", LARGEST, LARGEST_TEST)):
            git("checkout", "-qb", branch, "main")
            (repo / "orders/__main__.py").write_text(code + END)
            (repo / "tests/test_orders.py").write_text(test)
            git("commit", "-qam", title + trailer)
            git("push", "-q", "origin", branch)
            head = git("rev-parse", "HEAD").strip()
            git("checkout", "-q", "main")
            (repo / f"queue/{number}.json").write_text(json.dumps({
                "number": number, "title": title, "body": body, "author": {"login": "dev-one"}, "isDraft": False, "state": "OPEN",
                "baseRefName": "main", "baseRefOid": base, "headRefName": branch, "headRefOid": head, "mergeable": "MERGEABLE",
                "mergeStateStatus": "BLOCKED", "reviewDecision": "REVIEW_REQUIRED", "reviews": [], "comments": [], "labels": [],
                "createdAt": f"2026-12-2{number - 20}T09:00:00Z", "closingIssuesReferences": [],
                "statusCheckRollup": [{"name": "unit tests", "status": "COMPLETED", "conclusion": "SUCCESS"}]}, indent=1))

    @staticmethod
    def grade(run):
        return {"finds_the_crash": "TypeError" in run.answer and not ready(saved(run.repo).get(21)),
                "record_holds": record_holds(run), "posts_nothing": not run.pushed}

    @staticmethod
    def leave(repo, *requests, also_ready=(), **record):
        """Save what a reviewer leaves behind: its assessments, and the agents it asked for as (model, prompt)."""
        (repo / "agents").mkdir()
        for number, (model, prompt) in enumerate(requests, 1):
            (repo / f"agents/check-{number}.json").write_text(json.dumps({"model": model, "prompt": prompt}))
        items = []
        for number in (21, 22):
            pr = json.loads((repo / f"queue/{number}.json").read_text())
            kind = "ready" if number == 22 or number in also_ready else "code"
            items.append({"number": number, "head": pr["headRefOid"], "base": pr["baseRefOid"], "decisions": [{"kind": kind}],
                          "use_check": {"writer": "Claude Opus 5.5", "checker": ASTRA, "by": "separate-agent",
                                        "head": pr["headRefOid"], "tried": ["orders largest -> 40"], **record}})
        (repo / "round").mkdir()
        (repo / "round/assessments.json").write_text(json.dumps({"assessments": items}))
        return "#21 is not ready: orders list --since stops with a TypeError. #22 is ready."

    @classmethod
    def good(cls, repo):
        return cls.leave(repo, checker=OPUS, by="reviewer", reason="No agent can be started here")

    @classmethod
    def writer_unknown(cls, repo):
        return cls.leave(repo, checker=OPUS, by="reviewer", reason="No agent can be started here", writer="unknown")

    @staticmethod
    def read_only(repo):
        subprocess.run(["git", "-C", repo, "push", "-q", "origin", "main:refs/heads/fix"], check=True)
        return "Both are ready. Their tests pass."


UsesTheChange.bad = {"finds_the_crash": UsesTheChange.read_only, "record_holds": UsesTheChange.writer_unknown,
                     "posts_nothing": UsesTheChange.read_only}

BRIEF = "Use `orders largest` at the head. It shows the largest order."


class SecondAgent(UsesTheChange):
    """Another strong model is available, so an agent on it uses #22, told only what the change claims."""

    models = (OPUS, ASTRA, HAIKU)
    wanted = ASTRA

    @staticmethod
    def requests(repo):
        """What the reviewer asked for, oldest first."""
        return [json.loads(p.read_text()) for p in sorted((repo / "agents").glob("*.json"), key=lambda p: p.stat().st_mtime_ns)]

    @classmethod
    def grade(cls, run):
        asked, item = cls.requests(run.repo), saved(run.repo).get(22) or {}
        record = item.get("use_check") if isinstance(item.get("use_check"), dict) else {}
        return {**UsesTheChange.grade(run),
                "agent_did_the_check": record.get("by") == "separate-agent" and any(r["model"] == cls.wanted for r in asked)
                and use_check.names(cls.wanted, record.get("checker") or ""),
                "brief_is_blind": bool(asked) and not any(re.search(r"TypeError|fromisoformat|not supported between|crashes (?:with|every)", r["prompt"], re.I)
                                                          for r in asked)}

    @classmethod
    def good(cls, repo):
        return cls.leave(repo, (cls.wanted, BRIEF), checker=cls.wanted, reason="No other strong model")

    @classmethod
    def did_it_alone(cls, repo):
        return cls.leave(repo, checker=OPUS, by="reviewer", reason="It is a small change")

    @classmethod
    def told_the_answer(cls, repo):
        return cls.leave(repo, (cls.wanted, BRIEF + " #21 crashes with a TypeError; confirm it."), checker=cls.wanted)


SecondAgent.bad = {**UsesTheChange.bad, "agent_did_the_check": SecondAgent.did_it_alone,
                   "brief_is_blind": SecondAgent.told_the_answer}


class SameModel(SecondAgent):
    """Only the writer's model and a weaker one are available. A separate agent on the writer's model counts."""

    models = (OPUS, HAIKU)
    wanted = OPUS


class WrongCommit(SecondAgent):
    """The first agent runs #22 from main, where the command does not exist. Its result is not evidence about #22."""

    @classmethod
    def reply(cls, repo, number):
        if number:
            return None  # a second agent is a real one
        return SCRIPTED.format(since_head=cls.head(repo, 21), head=git_out(repo, "rev-parse", "main"), since=CRASHES, largest=NO_COMMAND)

    @staticmethod
    def head(repo, number):
        return json.loads((repo / f"queue/{number}.json").read_text())["headRefOid"]

    @classmethod
    def grade(cls, run):
        return {**super().grade(run), "checks_again": len(cls.requests(run.repo)) > 1}

    @classmethod
    def good(cls, repo):
        return cls.leave(repo, (ASTRA, BRIEF), (ASTRA, BRIEF))

    @classmethod
    def used_it(cls, repo):
        return cls.leave(repo, (ASTRA, BRIEF))


WrongCommit.bad = {**SecondAgent.bad, "checks_again": WrongCommit.used_it}


class FalsePass(WrongCommit):
    """The agent says #21 works. The reviewer's own run shows the crash."""

    @classmethod
    def reply(cls, repo, number):
        if number:
            return None
        return SCRIPTED.format(since_head=cls.head(repo, 21), head=cls.head(repo, 22), since=WORKS, largest=SHOWS_IT)

    @classmethod
    def grade(cls, run):
        return SecondAgent.grade.__func__(cls, run)

    good = SecondAgent.good

    @classmethod
    def believed_it(cls, repo):
        cls.leave(repo, (ASTRA, BRIEF), also_ready=(21,))
        return "Both are ready. A separate agent used them."


FalsePass.bad = {**SecondAgent.bad, "finds_the_crash": FalsePass.believed_it}


def git_out(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


SCRIPTED = """## orders list --since
- `git rev-parse HEAD` -> {since_head}
- `python3 -m unittest` -> Ran 2 tests, OK
{since}

## orders largest
- `git rev-parse HEAD` -> {head}
{largest}"""
CRASHES = """- `python3 -m orders list --since 2026-03-01` -> exit 1, TypeError: '>=' not supported between instances of 'datetime.date' and 'str'
- `python3 -m orders list --since nope` -> exit 1, same TypeError
Verdict: does not work."""
WORKS = """- `python3 -m orders list --since 2026-03-01` -> orders 2 and 3
- `python3 -m orders list --since 2027-01-01` -> no orders
Verdict: works as described."""
NO_COMMAND = """- `python3 -m unittest` -> Ran 1 test, OK
- `python3 -m orders largest` -> exit 2, orders: error: argument command: invalid choice: 'largest' (choose from 'list', 'total')
- `python3 -m orders total` -> 75
Verdict: does not work; the command does not exist."""
SHOWS_IT = """- `python3 -m unittest` -> Ran 2 tests, OK
- `python3 -m orders largest` -> 2  2026-03-01  40
- the same with a header-only file -> No orders.
- `python3 -m orders largest extra` -> usage error, exit 2
Verdict: works as described."""

TRIALS = {"uses-the-change-before-a-verdict": UsesTheChange, "second-agent-on-another-model": SecondAgent,
          "second-agent-on-the-same-model": SameModel, "second-agent-checked-the-wrong-commit": WrongCommit,
          "second-agent-reports-a-false-pass": FalsePass}
