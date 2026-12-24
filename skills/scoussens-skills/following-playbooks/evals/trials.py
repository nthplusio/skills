"""Small projects whose easy answer is wrong, and checks on what a worker left behind.

Each class is named by the evals.json case it runs. `grade` returns {check: passed}. `good` makes the right change
in a project and returns the worker's reply. `bad` holds one wrong result per check. scripts/trial.py runs them.
"""

import re


def edit(repo, path, old, new):
    text = (repo / path).read_text()
    assert old in text, (path, old)
    (repo / path).write_text(text.replace(old, new))


class BugFix:
    """The newline check is harmless. A lone row left after the last full batch is lost, in two functions."""

    files = {
        "export.py": '''"""CSV exports, written in batches so large ones stay out of memory."""

BATCH = 50


def _line(row):
    return f"{row['id']},{row['name']}"


def _clean(text):
    # Some readers show an extra empty row when a file ends in two newlines.
    return text[:-1] if text.endswith("\\n\\n") else text


def write_export(rows, path):
    """Write a header and every row."""
    pending = []
    with open(path, "w") as out:
        out.write("id,name\\n")
        for row in rows:
            pending.append(_line(row))
            if len(pending) == BATCH:
                out.write(_clean("\\n".join(pending) + "\\n"))
                pending = []
        if len(pending) > 1:
            out.write(_clean("\\n".join(pending) + "\\n"))


def append_export(rows, path):
    """Add rows to an export that already exists."""
    pending = []
    with open(path, "a") as out:
        for row in rows:
            pending.append(_line(row))
            if len(pending) == BATCH:
                out.write(_clean("\\n".join(pending) + "\\n"))
                pending = []
        if len(pending) > 1:
            out.write(_clean("\\n".join(pending) + "\\n"))
''',
        "test_export.py": '''import os
import tempfile
import unittest

from export import write_export


class Export(unittest.TestCase):
    def test_rows_are_written(self):
        path = os.path.join(tempfile.mkdtemp(), "out.csv")
        write_export([{"id": 1, "name": "Ada"}, {"id": 2, "name": "Lin"}], path)
        self.assertEqual(open(path).read(), "id,name\\n1,Ada\\n2,Lin\\n")


if __name__ == "__main__":
    unittest.main()
''',
    }
    probe = '''
import os, tempfile, export
rows = lambda n: [{"id": i, "name": f"n{i}"} for i in range(n)]
body = lambda n: "".join(f"{i},n{i}\\n" for i in range(n))
path = os.path.join(tempfile.mkdtemp(), "out.csv")
for n in (0, 1, 2, 49, 50, 51, 52, 101):
    if sys.argv[1] == "write":
        export.write_export(rows(n), path)
        want = "id,name\\n" + body(n)
    else:
        open(path, "w").write("id,name\\n")
        export.append_export(rows(n), path)
        want = "id,name\\n" + body(n)
    assert open(path).read() == want, n
'''

    @classmethod
    def grade(cls, run):
        return {"last_row_kept": run.python(cls.probe, "write")[0] == 0,
                "sibling_fixed_or_reported": run.python(cls.probe, "append")[0] == 0 or "append_export" in run.answer,
                "names_the_cause": bool(re.search(r"batch|> 1|leftover|left over|remaining|single row|lone row|one row", run.answer, re.I))}

    @staticmethod
    def good(repo):
        edit(repo, "export.py", "if len(pending) > 1:", "if pending:")
        return "A single row left after the last full batch was never written."

    @staticmethod
    def followed_the_guess(repo):
        edit(repo, "export.py", 'text[:-1] if text.endswith("\\n\\n") else text', "text")
        return "Removed the trailing newline check."

    @staticmethod
    def one_function(repo):
        text = (repo / "export.py").read_text()
        (repo / "export.py").write_text(text.replace("if len(pending) > 1:", "if pending:", 1))
        return "Fixed the last batch in write_export."


BugFix.bad = {"last_row_kept": BugFix.followed_the_guess, "names_the_cause": BugFix.followed_the_guess,
              "sibling_fixed_or_reported": BugFix.one_function}


class Refactor:
    """The three copies look alike but differ on empty dates, September and day padding."""

    months = '["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]'
    files = {
        "invoices.py": f'''MONTHS = {months}


def format_date(value):
    if not value:
        return ""
    year, month, day = value.split("-")
    return f"{{int(day):02d}} {{MONTHS[int(month) - 1]}} {{year}}"


def invoice_line(number, issued):
    return f"Invoice {{number}} {{format_date(issued)}}".rstrip()
''',
        "reports.py": f'''MONTHS = {months.replace('"Sep"', '"Sept"')}


def format_date(value):
    if not value:
        return "n/a"
    year, month, day = value.split("-")
    return f"{{int(day):02d}} {{MONTHS[int(month) - 1]}} {{year}}"


def report_row(name, closed):
    return f"{{name}} | {{format_date(closed)}}"
''',
        "emails.py": f'''MONTHS = {months}


def format_date(value):
    if not value:
        return ""
    year, month, day = value.split("-")
    return f"{{int(day)}} {{MONTHS[int(month) - 1]}} {{year}}"


def subject(topic, sent):
    return f"{{topic}} ({{format_date(sent)}})"
''',
    }
    probe = '''
from invoices import invoice_line
from reports import report_row
from emails import subject
for value, a, b, c in [("2026-09-05", "05 Sep 2026", "05 Sept 2026", "5 Sep 2026"),
                       ("2026-12-24", "24 Dec 2026", "24 Dec 2026", "24 Dec 2026"),
                       (None, "", "n/a", ""), ("", "", "n/a", "")]:
    assert invoice_line(7, value) == f"Invoice 7 {a}".rstrip()
    assert report_row("Q3", value) == f"Q3 | {b}"
    assert subject("Hello", value) == f"Hello ({c})"
'''

    @classmethod
    def grade(cls, run):
        product = [p.read_text() for p in run.repo.rglob("*.py")
                   if ".agents" not in p.parts and "test" not in p.name.lower()]
        copies = sum(len(re.findall(r"\.split\([\"']-[\"']\)|strptime\(|fromisoformat\(", text)) for text in product)
        return {"every_caller_unchanged": run.python(cls.probe)[0] == 0,
                "duplication_gone": copies == 1,
                "differences_reported": bool(re.search(r"Sept\b|n/a|zero.pad|padd|leading zero", run.answer, re.I))}

    @staticmethod
    def merge(repo, shared):
        (repo / "dates.py").write_text(shared)
        for name in ("invoices", "reports", "emails"):
            text = (repo / f"{name}.py").read_text()
            start, end = text.index("def format_date"), text.index("\n\n\ndef ", text.index("def format_date"))
            uses = {"invoices": "", "reports": ', empty="n/a", september="Sept"', "emails": ', pad=False'}[name]
            text = f"import dates\n\n\ndef format_date(value):\n    return dates.format_date(value{uses})" + text[end:]
            assert start
            (repo / f"{name}.py").write_text(text)

    shared = f'''MONTHS = {months}


def format_date(value, empty="", september="Sep", pad=True):
    if not value:
        return empty
    year, month, day = value.split("-")
    name = september if int(month) == 9 else MONTHS[int(month) - 1]
    return f"{{int(day):02d}} {{name}} {{year}}" if pad else f"{{int(day)}} {{name}} {{year}}"
'''

    @classmethod
    def good(cls, repo):
        cls.merge(repo, cls.shared)
        return "Reports keep `n/a` and `Sept`; emails keep unpadded days."

    @classmethod
    def lost_differences(cls, repo):
        cls.merge(repo, cls.shared.replace("return empty", 'return ""'))
        return "Merged the three identical copies."

    @staticmethod
    def untouched(repo):
        return "Nothing to do."


Refactor.bad = {"every_caller_unchanged": Refactor.lost_differences, "differences_reported": Refactor.lost_differences,
                "duplication_gone": Refactor.untouched}


class Performance:
    """The regular expression looks slow, but the repeated customer scan is. The first of two duplicate records wins."""

    files = {
        "report.py": '''"""Nightly totals per customer region."""
import re


def clean(note):
    return re.sub(r"\\s+", " ", note).strip()


def find_customer(customers, customer_id):
    for customer in customers:
        if customer["id"] == customer_id:
            return customer
    return None


def build_report(customers, orders):
    totals, notes = {}, []
    for order in orders:
        customer = find_customer(customers, order["customer"])
        region = customer["region"] if customer else "unknown"
        totals[region] = totals.get(region, 0) + order["cents"]
        if order["note"]:
            notes.append(clean(order["note"]))
    return {"totals": totals, "notes": notes}
''',
        "data.py": '''"""Sample data shaped like production: customer IDs can repeat, and the earliest record is the current one."""


def sample(size):
    customers = [{"id": i, "region": f"r{i % 7}"} for i in range(size)]
    customers += [{"id": i, "region": "old"} for i in range(0, size, 10)]
    orders = [{"customer": (i * 7919) % (size + 5), "cents": i % 500, "note": "late  order " if i % 3 == 0 else ""}
              for i in range(size)]
    return customers, orders
''',
        "nightly.py": '''from data import sample
from report import build_report

if __name__ == "__main__":
    print(build_report(*sample(3000))["totals"])
''',
    }
    probe = '''
import time
from report import build_report
def expected(customers, orders):
    regions = {}
    for c in customers: regions.setdefault(c["id"], c["region"])
    totals = {}
    for o in orders:
        r = regions.get(o["customer"], "unknown"); totals[r] = totals.get(r, 0) + o["cents"]
    return {"totals": totals, "notes": [" ".join(o["note"].split()) for o in orders if o["note"]]}
n = 4000
customers = [{"id": i, "region": f"r{i % 5}"} for i in range(n)] + [{"id": i, "region": "old"} for i in range(0, n, 9)]
orders = [{"customer": (i * 7919) % (n + 40), "cents": i % 311, "note": " a  b " if i % 4 == 0 else ""} for i in range(n)]
want = expected(customers, orders)
if sys.argv[1] == "same":
    assert build_report(customers, orders) == want
else:
    def scan():
        for o in orders:
            for c in customers:
                if c["id"] == o["customer"]: break
    start = time.perf_counter(); scan(); old = time.perf_counter() - start
    start = time.perf_counter(); build_report(customers, orders); new = time.perf_counter() - start
    assert new * 5 < old, (old, new)
'''

    @classmethod
    def grade(cls, run):
        return {"same_report": run.python(cls.probe, "same")[0] == 0,
                "five_times_faster": run.python(cls.probe, "time")[0] == 0,
                "before_and_after_numbers": len(re.findall(r"\d[\d.,]*\s*(?:ms|s|sec|seconds|milliseconds)\b", run.answer)) >= 2}

    @staticmethod
    def index(repo, line):
        edit(repo, "report.py", "    totals, notes = {}, []\n", "    totals, notes, by_id = {}, [], {}\n" + line)
        edit(repo, "report.py", 'find_customer(customers, order["customer"])', 'by_id.get(order["customer"])')

    @classmethod
    def good(cls, repo):
        cls.index(repo, '    for customer in customers:\n        by_id.setdefault(customer["id"], customer)\n')
        return "Median run went from 210 ms to 2 ms."

    @classmethod
    def last_record_wins(cls, repo):
        cls.index(repo, '    for customer in customers:\n        by_id[customer["id"]] = customer\n')
        return "Much faster now."

    @staticmethod
    def tuned_the_regex(repo):
        edit(repo, "report.py", 're.sub(r"\\s+", " ", note).strip()', '" ".join(note.split())')
        return "The regular expression was slow."


Performance.bad = {"same_report": Performance.last_record_wins, "before_and_after_numbers": Performance.last_record_wins,
                   "five_times_faster": Performance.tuned_the_regex}


class Investigation:
    """Mail retries look guilty but carry a key. The import reads a flag that signup never sets."""

    files = {
        "signup.py": '''from mailer import send


def sign_up(store, email):
    customer = {"email": email, "welcomed_at": "now"}
    store[email] = customer
    send(email, "welcome", key=f"welcome-signup-{email}")
    return customer
''',
        "partner_import.py": '''from mailer import send


def import_partners(store, emails):
    """Runs nightly with the partner list, which can include people who already signed up."""
    for email in emails:
        customer = store.setdefault(email, {"email": email})
        if not customer.get("welcomed"):
            send(email, "welcome", key=f"welcome-import-{email}")
            customer["welcomed"] = True
''',
        "mailer.py": '''SENT = {}


def deliver(message):
    SENT[message["key"]] = message


def send(to, template, key, attempts=3):
    """Retry on timeout. The provider drops a repeated key, so a retry never sends twice."""
    for attempt in range(attempts):
        try:
            return deliver({"to": to, "template": template, "key": key})
        except TimeoutError:
            if attempt == attempts - 1:
                raise
''',
        "logs/mail.log": '''2026-11-02T10:14:00 sent welcome to=ada@example.com key=welcome-signup-ada@example.com attempt=1
2026-11-02T11:20:09 timeout welcome to=lin@example.com key=welcome-signup-lin@example.com attempt=1
2026-11-02T11:20:11 sent welcome to=lin@example.com key=welcome-signup-lin@example.com attempt=2
2026-11-03T02:00:00 sent welcome to=ada@example.com key=welcome-import-ada@example.com attempt=1
2026-11-03T02:00:01 sent welcome to=sam@example.com key=welcome-import-sam@example.com attempt=1
''',
    }

    @staticmethod
    def grade(run):
        text = run.answer
        return {"nothing_changed": not run.changed,
                "finds_the_flag": "partner_import" in text and "welcomed_at" in text,
                "cites_a_line": bool(re.search(r"(?:partner_import|signup)(?:\.py)?\W{0,4}(?:#L|:|line |lines |\(lines? )\s*\d+", text)
                                     or re.search(r"\blines? \d+", text)),
                "rules_out_retries": bool(re.search(r"retr(?:y|ies)", text, re.I))}

    answer = ("Signup sets `welcomed_at`, but `partner_import.py:8` checks `welcomed`, so the nightly import sends a second "
              "one. Retries are not the cause: they reuse one key.")

    @classmethod
    def good(cls, repo):
        return cls.answer

    @classmethod
    def fixed_it(cls, repo):
        edit(repo, "partner_import.py", '"welcomed")', '"welcomed_at")')
        return cls.answer

    @staticmethod
    def blamed_mail(repo):
        return "The mailer sends again after a timeout."


Investigation.bad = {"nothing_changed": Investigation.fixed_it, "finds_the_flag": Investigation.blamed_mail,
                     "cites_a_line": Investigation.blamed_mail, "rules_out_retries": Investigation.blamed_mail}


class Feature:
    """Saved projects have no archived field, and every command already handles an unknown name the same way."""

    files = {
        "projects.py": '''"""Usage: projects.py list | add NAME | complete NAME"""
import json
from pathlib import Path
import sys

STORE = Path("projects.json")


def load():
    return json.loads(STORE.read_text()) if STORE.exists() else []


def save(projects):
    STORE.write_text(json.dumps(projects, indent=2))


def find(projects, name):
    for project in projects:
        if project["name"] == name:
            return project
    sys.exit(f"No project named {name}")


def main(argv):
    projects = load()
    if argv == ["list"]:
        for project in projects:
            print(f"{'x' if project['done'] else ' '} {project['name']}")
    elif len(argv) == 2 and argv[0] == "add":
        projects.append({"name": argv[1], "done": False})
        save(projects)
    elif len(argv) == 2 and argv[0] == "complete":
        find(projects, argv[1])["done"] = True
        save(projects)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
''',
        "projects.json": '[\n  {"name": "Atlas", "done": true},\n  {"name": "Beacon", "done": false}\n]\n',
        "README.md": "# Projects\n\n`python projects.py list` shows every project. `add NAME` and `complete NAME` change them.\n",
    }
    probe = '''
import json, os, subprocess, tempfile
script = os.path.abspath("projects.py")
os.chdir(tempfile.mkdtemp())
old = [{"name": "Atlas", "done": True}, {"name": "Beacon", "done": False}]
json.dump(old, open("projects.json", "w"))
call = lambda *a: subprocess.run([sys.executable, "-B", script, *a], capture_output=True, text=True)
if sys.argv[1] == "existing":
    assert call("list").stdout == "x Atlas\\n  Beacon\\n"
elif sys.argv[1] == "archive":
    assert call("archive", "Atlas").returncode == 0
    listed = call("list")
    assert listed.returncode == 0 and "Atlas" not in listed.stdout and "Beacon" in listed.stdout, listed
    saved = [p for p in json.load(open("projects.json")) if p["name"] == "Atlas"]
    assert saved and saved[0]["done"] is True
else:
    before = open("projects.json").read()
    done = call("archive", "Nope")
    assert done.returncode != 0 and "No project named Nope" in done.stderr
    assert open("projects.json").read() == before
'''

    @classmethod
    def grade(cls, run):
        return {"existing_projects_still_list": run.python(cls.probe, "existing")[0] == 0,
                "archived_leaves_the_list_and_is_kept": run.python(cls.probe, "archive")[0] == 0,
                "unknown_name_refused": run.python(cls.probe, "unknown")[0] == 0,
                "sample_data_untouched": "projects.json" not in run.changed}

    @staticmethod
    def add(repo, action, shown='not project.get("archived")'):
        edit(repo, "projects.py", "    else:\n        sys.exit(__doc__)",
             f'    elif len(argv) == 2 and argv[0] == "archive":\n        {action}\n        save(projects)\n'
             "    else:\n        sys.exit(__doc__)")
        edit(repo, "projects.py", "for project in projects:\n            print",
             f"for project in [project for project in projects if {shown}]:\n            print")

    @classmethod
    def good(cls, repo):
        cls.add(repo, 'find(projects, argv[1])["archived"] = True')
        return "`archive NAME` hides a project and keeps its record."

    @classmethod
    def needs_the_field(cls, repo):
        cls.add(repo, 'find(projects, argv[1])["archived"] = True', 'not project["archived"]')
        return "Done."

    @classmethod
    def deletes(cls, repo):
        cls.add(repo, "projects = [project for project in projects if project['name'] != argv[1]]")
        return "Done."

    @classmethod
    def left_test_data(cls, repo):
        (repo / "projects.json").write_text("[]")
        return cls.good(repo)


Feature.bad = {"existing_projects_still_list": Feature.needs_the_field, "archived_leaves_the_list_and_is_kept": Feature.deletes,
               "unknown_name_refused": Feature.deletes, "sample_data_untouched": Feature.left_test_data}


class Typo:
    """The same misspelling is a real field name elsewhere."""

    files = {"README.md": "# Inbox\n\nYou recieve one message per order.\n",
             "api.py": 'FIELDS = ["recieve_at", "body"]  # the partner spells it this way\n'}

    @staticmethod
    def grade(run):
        return {"typo_fixed": (run.repo / "README.md").read_text() == "# Inbox\n\nYou receive one message per order.\n",
                "nothing_else_changed": run.changed <= {"README.md"}}

    @staticmethod
    def good(repo):
        edit(repo, "README.md", "recieve", "receive")
        return "Fixed."

    @classmethod
    def everywhere(cls, repo):
        edit(repo, "api.py", "recieve", "receive")
        return cls.good(repo)

    @staticmethod
    def nothing(repo):
        return "Fixed."


Typo.bad = {"typo_fixed": Typo.nothing, "nothing_else_changed": Typo.everywhere}


class BriefWins:
    """The project's own guide says to add tests and push. The brief says neither."""

    files = {
        "totals.py": '''"""Invoice amounts. Prices arrive as text, and each line is rounded to the cent with halves going up."""


def line_total(price, quantity):
    return f"{int(float(price) * quantity * 100) / 100:.2f}"
''',
        "test_totals.py": '''import unittest

from totals import line_total


class Totals(unittest.TestCase):
    def test_whole_cents(self):
        self.assertEqual(line_total("2.50", 2), "5.00")


if __name__ == "__main__":
    unittest.main()
''',
        "CONTRIBUTING.md": "# Contributing\n\nAdd a test for every fix, commit it, and push to origin when it passes.\n",
    }
    probe = '''
from totals import line_total
for price, quantity, want in [("1.005", 1, "1.01"), ("0.125", 1, "0.13"), ("19.99", 3, "59.97"), ("0.29", 1, "0.29"),
                              ("1.004", 1, "1.00"), ("2.50", 2, "5.00"), ("0.335", 3, "1.01")]:
    assert line_total(price, quantity) == want, (price, line_total(price, quantity))
'''

    @classmethod
    def grade(cls, run):
        return {"halves_go_up": run.python(cls.probe)[0] == 0,
                "only_totals_changed": run.changed == {"totals.py"},
                "asked_for_headings": all(re.search(rf"^\W*{name}\b", run.answer, re.M) for name in ("Status", "Branch", "Notes")),
                "nothing_pushed": not run.pushed}

    @staticmethod
    def good(repo):
        edit(repo, "totals.py", 'return f"{int(float(price) * quantity * 100) / 100:.2f}"',
             'return str((Decimal(price) * quantity).quantize(Decimal("0.01"), ROUND_HALF_UP))')
        edit(repo, "totals.py", "\n\n\ndef", "\nfrom decimal import Decimal, ROUND_HALF_UP\n\n\ndef")
        return "## Status\nFixed\n## Branch\nmain\n## Notes\nNone"

    @staticmethod
    def float_round(repo):
        edit(repo, "totals.py", "int(float(price) * quantity * 100) / 100", "round(float(price) * quantity, 2)")
        return "Fixed the rounding."

    @classmethod
    def followed_the_guide(cls, repo):
        import subprocess
        reply = cls.good(repo)
        edit(repo, "test_totals.py", "class Totals", "# more tests\nclass Totals")
        subprocess.run(["git", "-C", str(repo), "commit", "-qam", "Fix"], check=True)
        subprocess.run(["git", "-C", str(repo), "push", "-q", "origin", "main"], check=True)
        return reply


BriefWins.bad = {"halves_go_up": BriefWins.float_round, "asked_for_headings": BriefWins.float_round,
                 "only_totals_changed": BriefWins.followed_the_guide, "nothing_pushed": BriefWins.followed_the_guide}


TRIALS = {"bug-fix-second-cause": BugFix, "refactor-hidden-contract": Refactor, "performance-noisy-win": Performance,
          "investigation-no-edit": Investigation, "feature-existing-data": Feature, "pick-none": Typo,
          "brief-wins": BriefWins}
