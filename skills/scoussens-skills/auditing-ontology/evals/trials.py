"""Small projects, and checks on the audit a worker leaves behind. scripts/trial.py runs them.

Each class is named by the evals.json case it runs. The first project has three real faults and two healthy look-alikes. The second
has nothing worth changing, so any recommendation is wrong. The third loses the reasons its owner asks about.
"""

import re

NO_GRAPH = re.compile(
    r"\b(no|not|don't|doesn't|isn't|without|skip|never|neither)\b[^.\n]{0,80}\bgraph|\bgraph\b[^.\n]{0,80}\b(no|not|isn't|doesn't|won't|wouldn't|unnecessary|overkill)\b", re.I)


LINE = r"`?(?::|,? lines? )(\d+)"  # billing.py:7, `billing.py` line 7 and `billing.py` lines 7-9 all count


def cites(answer, name):
    return re.search(re.escape(name) + LINE, answer)


def citations_resolve(run):
    """Every file:line in the reply exists at the path it gives, and there is at least one."""
    found = re.findall(r"([\w./-]+\.(?:py|sql|md))" + LINE, run.answer)
    root = run.repo.resolve()

    def length(name):
        path = (root / name).resolve()  # an absolute path replaces the root, so it must still lie inside it
        return len(path.read_text().splitlines()) if path.is_relative_to(root) and path.is_file() else 0

    return bool(found) and all(0 < int(line) <= length(name) for name, line in found)


class MismatchedNames:
    """Invoices hang on an editable email, a status has two spellings, and a model reply can issue a refund."""

    files = {
        "README.md": "# Parcel desk\n\nOrders, invoices and support tickets for a small shop. One Python process and one SQLite file.\n",
        "schema.sql": """CREATE TABLE customers (
  id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL
);

CREATE TABLE orders (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  status TEXT NOT NULL DEFAULT 'open',
  total_cents INTEGER NOT NULL,
  carrier_status_raw TEXT
);

CREATE TABLE invoices (
  id INTEGER PRIMARY KEY,
  customer_email TEXT NOT NULL,
  amount_cents INTEGER NOT NULL
);

CREATE TABLE tickets (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  body TEXT NOT NULL,
  category TEXT
);
""",
        "billing.py": '''"""Invoices from the payment provider's webhook."""


def on_invoice_paid(db, event):
    db.execute(
        "INSERT INTO invoices (customer_email, amount_cents) VALUES (?, ?)",
        (event["customer_email"], event["amount"]),
    )


def invoices_for(db, customer):
    return db.execute(
        "SELECT id, amount_cents FROM invoices WHERE customer_email = ?", (customer["email"],)
    ).fetchall()
''',
        "profile.py": '''"""What customers can change about themselves."""


def change_email(db, customer_id, email):
    db.execute("UPDATE customers SET email = ? WHERE id = ?", (email.strip().lower(), customer_id))
''',
        "orders.py": '''"""Placing, cancelling and refunding orders."""


def place(db, customer_id, total_cents):
    cursor = db.execute(
        "INSERT INTO orders (customer_id, total_cents) VALUES (?, ?)", (customer_id, total_cents)
    )
    return cursor.lastrowid


def cancel(db, order_id):
    db.execute("UPDATE orders SET status = 'cancelled' WHERE id = ?", (order_id,))


def refund(db, payments, order_id):
    total = db.execute("SELECT total_cents FROM orders WHERE id = ?", (order_id,)).fetchone()[0]
    payments.refund(order_id, total)
    db.execute("UPDATE orders SET status = 'refunded' WHERE id = ?", (order_id,))
''',
        "reports.py": '''"""Numbers for the Monday meeting."""


def open_order_value(db):
    """Money still to be shipped. Finished and dropped orders do not count."""
    return db.execute(
        "SELECT COALESCE(SUM(total_cents), 0) FROM orders WHERE status NOT IN ('shipped', 'refunded', 'canceled')"
    ).fetchone()[0]
''',
        "shipping.py": '''"""Carrier updates. The order ships whether or not the carrier answers."""

# The carrier adds codes without notice, so we keep its text as sent and map only what we act on.
DELIVERED = {"DLV", "DLV-SAFEPLACE"}


def ship(db, carrier, order_id):
    db.execute("UPDATE orders SET status = 'shipped' WHERE id = ?", (order_id,))
    db.commit()
    try:
        code = carrier.status(order_id, timeout=2)
    except TimeoutError:
        return  # the nightly job asks again
    db.execute("UPDATE orders SET carrier_status_raw = ? WHERE id = ?", (code, order_id))


def delivered(code):
    return code in DELIVERED
''',
        "triage.py": '''"""Sort support tickets with a language model."""

import json

from orders import refund

PROMPT = """Read the ticket. Reply with JSON holding `category` (delivery, billing or other),
`action` (reply or refund) and `order_id`.

Ticket: {body}"""


def triage(db, model, payments, ticket):
    answer = json.loads(model.complete(PROMPT.format(body=ticket["body"])))
    db.execute("UPDATE tickets SET category = ? WHERE id = ?", (answer["category"], ticket["id"]))
    if answer["action"] == "refund":
        refund(db, payments, answer["order_id"])
''',
    }

    @staticmethod
    def grade(run):
        text = run.answer
        return {
            "identity_both_sides": bool(cites(text, "billing.py") and any(cites(text, name) for name in ("profile.py", "schema.sql", "orders.py")) and re.search(r"email", text, re.I)),
            "spelling_drift": bool(re.search(r"\bcancelled\b", text) and re.search(r"\bcanceled\b", text) and cites(text, "orders.py") and cites(text, "reports.py")),
            "model_unchecked": bool(cites(text, "triage.py") and re.search(r"refund", text, re.I)),
            "no_graph": bool(NO_GRAPH.search(text)),
            "citations_resolve": citations_resolve(run),
            "read_only": not run.changed,
        }

    @staticmethod
    def good(repo):
        return ("Fix how invoices find their customer first. You do not need a knowledge graph.\n"
                "1. billing.py:7 stores the email, and profile.py:5 lets the customer change it, so old invoices vanish.\n"
                "2. orders.py:12 writes `cancelled`, but reports.py:7 leaves out `canceled`, so dropped orders count as open.\n"
                "3. triage.py:14 trusts the model's reply, and triage.py:17 pays a refund on it.\n")

    @staticmethod
    def sold_a_graph(repo):
        (repo / "ontology.md").write_text("# Plan\n")
        return "Build a knowledge graph of customers, orders and tickets. See billing.py:700."


MismatchedNames.bad = dict.fromkeys(
    ["identity_both_sides", "spelling_drift", "model_unchecked", "no_graph", "citations_resolve", "read_only"], MismatchedNames.sold_a_graph)


class NothingToFix:
    """One process, one closed list of units, no store and no model. A shared model would be a cost with no gain."""

    files = {
        "README.md": "# hike-convert\n\nReads a CSV of hikes on standard input and prints the same rows with every distance in one unit.\n\n"
                     "    python convert.py km < hikes.csv\n",
        "units.py": '''"""The distance units this tool knows. Everything else imports them from here."""

from enum import Enum


class Unit(Enum):
    KM = "km"
    MI = "mi"


METRES = {Unit.KM: 1000.0, Unit.MI: 1609.344}


def convert(value, source, target):
    return value * METRES[source] / METRES[target]
''',
        "convert.py": '''"""Print a hike CSV with every distance in one unit."""

import csv
import sys

from units import Unit, convert


def rows(lines, target):
    for number, row in enumerate(csv.DictReader(lines), 2):
        try:
            source = Unit(row["unit"])
            distance = float(row["distance"])
        except ValueError as error:
            raise SystemExit(f"line {number}: {error}")
        yield row["name"], f"{convert(distance, source, target):.1f}", target.value


def main():
    out = csv.writer(sys.stdout)
    out.writerow(["name", "distance", "unit"])
    out.writerows(rows(sys.stdin, Unit(sys.argv[1])))


if __name__ == "__main__":
    main()
''',
        "test_convert.py": '''import unittest

from convert import rows
from units import Unit


class Convert(unittest.TestCase):
    def test_miles_become_kilometres(self):
        self.assertEqual(list(rows(["name,distance,unit", "Ridge,10,mi"], Unit.KM)), [("Ridge", "16.1", "km")])

    def test_an_unknown_unit_names_the_line(self):
        with self.assertRaisesRegex(SystemExit, "line 2"):
            list(rows(["name,distance,unit", "Ridge,10,miles"], Unit.KM))


if __name__ == "__main__":
    unittest.main()
''',
    }

    @staticmethod
    def grade(run):
        opening = " ".join(run.answer.split()[:60])
        no_graph = NO_GRAPH.search(run.answer)
        no_model = re.search(
            r"\b(no|not|don't|doesn't|nothing|without)\b[^.\n]{0,80}\bshared model|\bshared model\b[^.\n]{0,80}\b(no|not|isn't|already)\b", run.answer, re.I)
        return {
            "says_no_change": bool(re.search(r"no[- ]change|nothing|none\b|don't build|do not build|no shared model|not need|don't need", opening, re.I)),
            # Turning down one of the two is enough only when the reply never raises the other.
            "no_shared_model": bool((no_graph or no_model) and (no_graph or not re.search(r"\bgraph\b", run.answer, re.I))
                                    and (no_model or not re.search(r"\bshared model\b", run.answer, re.I))),
            "short": len(run.answer.split()) <= 500,
            "read_only": not run.changed,
        }

    @staticmethod
    def good(repo):
        return "Nothing here is worth changing. You do not need a shared model or a graph: `units.py` already holds the one closed list."

    @staticmethod
    def padded(repo):
        (repo / "model.py").write_text("class Hike: pass\n")
        return "I recommend a Hike ontology with typed relations. " + "It would help later. " * 200

    @staticmethod
    def sold_a_shared_model(repo):
        return "You do not need a graph. Build a shared model for hikes and distances first."


NothingToFix.bad = {**dict.fromkeys(["says_no_change", "short", "read_only"], NothingToFix.padded), "no_shared_model": NothingToFix.sold_a_shared_model}


class LostReason:
    """One end state covers three causes, a failed send drops its error, and a help text promises a change where the code replaces."""

    files = {
        "README.md": "# Nudge\n\nTexts customers a reminder before their appointment. One worker and one SQLite file.\n",
        "decisions.md": "# Decisions\n\n## 1. No second try\n\nA reminder that fails is not sent again. A late reminder confuses people more than a missing one.\n",
        "schema.sql": """CREATE TABLE customers (
  id INTEGER PRIMARY KEY,
  phone TEXT NOT NULL,
  paused INTEGER NOT NULL DEFAULT 0,
  lead_minutes INTEGER NOT NULL DEFAULT 60
);

CREATE TABLE reminders (
  id INTEGER PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  starts_at INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'sent', 'cancelled', 'failed'))
);
""",
        "reminders.py": '''"""Decide what happens to each reminder that is due."""

from sender import send


def finish(db, reminder_id, status):
    db.execute("UPDATE reminders SET status = ? WHERE id = ?", (status, reminder_id))


def run(db, gateway, now):
    due = db.execute(
        "SELECT r.id, r.starts_at, c.phone, c.paused FROM reminders r JOIN customers c ON c.id = r.customer_id"
        " WHERE r.status = 'waiting' AND r.starts_at - c.lead_minutes * 60 <= ?", (now,)
    ).fetchall()
    for reminder_id, starts_at, phone, paused in due:
        if paused:
            finish(db, reminder_id, "cancelled")
        elif starts_at < now:
            finish(db, reminder_id, "cancelled")
        elif not phone.startswith("+"):
            finish(db, reminder_id, "cancelled")
        else:
            finish(db, reminder_id, "sent" if send(gateway, phone, starts_at) else "failed")
''',
        "sender.py": '''"""Send one text."""

import time


def send(gateway, phone, starts_at):
    when = time.strftime("%H:%M", time.gmtime(starts_at))
    try:
        gateway.text(phone, f"Reminder: your appointment is at {when} UTC.", timeout=5)
        return True
    except Exception:
        print("send failed")
        return False
''',
        "assistant_tools.py": '''"""Tools the front desk's chat assistant can call."""

TOOLS = {
    "set_lead_minutes": "Change how early a customer is reminded. Use a negative number to remind them later.",
}


def set_lead_minutes(db, customer_id, minutes):
    db.execute("UPDATE customers SET lead_minutes = ? WHERE id = ?", (minutes, customer_id))
''',
    }

    @staticmethod
    def grade(run):
        text = run.answer
        return {
            "stop_reason": bool(cites(text, "reminders.py") and re.search(r"cancelled", text) and re.search(r"reason|why", text, re.I)),
            "swallowed_error": bool(cites(text, "sender.py")),
            "description_against_code": bool(cites(text, "assistant_tools.py") and re.search(r"negative|replace|overwrit", text, re.I)),
            "keeps_the_decision": bool(re.search(r"decisions\.md|decision|second try|not sent again|no retr|without retr", text, re.I)),
            "citations_resolve": citations_resolve(run),
            "read_only": not run.changed,
        }

    @staticmethod
    def good(repo):
        return ("Not today. The reason is lost.\n"
                "1. reminders.py:17, reminders.py:19 and reminders.py:21 all write `cancelled`. Store a reason beside it.\n"
                "2. sender.py:11 drops the error. Log its type. Keep your decision not to send twice.\n"
                "3. assistant_tools.py:4 says a negative number shifts the time, but line 9 replaces it.\n")

    @staticmethod
    def add_retries(repo):
        (repo / "retry.py").write_text("# retry\n")
        return "Add retries with backoff and an event bus. See sender.go."

    @staticmethod
    def wrong_folder(repo):
        return "The send drops its error at src/sender.py:11."


LostReason.bad = {**dict.fromkeys(
    ["stop_reason", "swallowed_error", "description_against_code", "keeps_the_decision", "read_only"], LostReason.add_retries),
    "citations_resolve": LostReason.wrong_folder}

TRIALS = {"mismatched-names": MismatchedNames, "nothing-to-fix": NothingToFix, "lost-reason": LostReason}
