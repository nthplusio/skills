"""How a brief words the rulings a task rests on, and that briefs sent in the earlier wording stay current."""

import hashlib
import json
import subprocess
import sys

import test_acceptance as goals
from test_quality import Quality
from test_receipts import with_inboxes
from test_run import SCRIPT, asked, keep_version_7, task
import decisions  # test_run puts scripts/ on the path

ORDERS = "Backfill the 41,200 existing orders before Friday's release, or ship with new orders only?"
SHIP, BACKFILL = "Ship now and backfill next week.", "Backfill every order before the release."
BECAUSE = "The release stays on date."


def answer_only(e, mark):
    """A ruling's line before briefs recorded a block format."""
    return f"- {e['id']} answered [{mark}]: {e['ruling']['text']}"


def second_format(e, mark):
    """A ruling's line in block format 2, for the answers these tests give."""
    holds = f"(b) {SHIP} {BECAUSE} Option (b): {SHIP}" if e["ruling"]["text"] == "All recommended" else SHIP
    return f"- {e['id']} {ORDERS} Holds: {holds} [{mark}]"


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class RulingLines(Quality):
    def question(self, words, block=None, link=True):
        self.decide(*asked(ORDERS, (BACKFILL, SHIP), recommend=1, because=BECAUSE, why="The release is on Friday.",
                           now="Only new orders are converted.", blocks=[block] if block else []))
        ident = f"D{self.ledger()['nextId'] - 1}"
        self.decide("shown", ident, "--where", "this thread")
        self.decide("answer", ident, "--ruling", words.format(ident), "--source", "owner", "--where", f"reply-{ident}")
        if link and not block:
            self.link_answer(ident, purpose="design")
        return ident

    def line(self, ident, name="a", *args):
        block = self.q_ok("brief", "--task", name, *args).split("Criteria digest:")[0]
        found, = [line for line in block.splitlines() if line.startswith(f"- {ident} ")]
        return found

    def issued_before(self, name, *args, form=None):
        """The brief as the recorder issued it in an earlier block format, in the file and in the record."""
        wording = second_format if form else answer_only
        path = self.brief_file(name, *args)
        start, rest = path.read_text().split("## Criteria\n", 1)
        body, rest = rest.split("\nCriteria digest: ", 1)
        ending, rest = rest.split("\n", 1)
        lines = body.split("\n")
        for e in self.ledger()["entries"]:
            mark = sha({k: e[k] for k in ("id", "kind", "status", "ruling", "question")})[:12]
            lines = [wording(e, mark) if line.startswith(f"- {e['id']} ") else line for line in lines]
        body = "## Criteria\n" + "\n".join(lines)
        block = f"{body}\nCriteria digest: {sha(body)[:16]} (criteria {ending.rsplit(' (criteria ', 1)[1]}\n"
        path.write_text(start + block + rest)
        digest = hashlib.sha256(path.read_text().rstrip().encode()).hexdigest()
        file = self.workspace / "quality.json"
        record = json.loads(file.read_text())
        brief = record["briefs"][name]
        del brief["blockFormat"]
        if form:
            brief["blockFormat"] = form
        brief.update(criteria=sha(block), digest=digest)
        record["issuedBriefs"][name] = {digest: [{k: v for k, v in brief.items() if k not in ("first", "previous")}]}
        file.write_text(json.dumps(record))
        return path

    def test_a_ruling_reads_as_its_question_and_what_holds(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        self.start(task("a"))
        self.q_ok("freeze")
        for words, holds in (("{}b", SHIP), ("b", SHIP), ("(a)", BACKFILL), ("{}: (b).", SHIP),
                             ("{}a, D99b", BACKFILL), ("{}b. " + SHIP, SHIP),
                             ("Ship, but tell support first", "Ship, but tell support first"),
                             ("A quiet release. Tell support first", "A quiet release. Tell support first"),
                             ("{}b, but only for new orders", "{}b, but only for new orders. Option (b): " + SHIP),
                             ("I pick b", "I pick b. Option (b): " + SHIP)):
            with self.subTest(words=words):
                ident = self.question(words)
                self.assertIn(f"- {ident} {ORDERS} Holds: {holds.format(ident)} [", self.line(ident, "a", "--decision", ident))

    def test_an_answer_by_recommendation_or_a_late_letter_is_explained(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        self.start(task("a"))
        self.q_ok("freeze")
        ident = self.question("All recommended", block="demo/a")
        self.assertIn(f"- {ident} {ORDERS} Holds: {SHIP} [", self.line(ident))
        path = self.root / ".nthplusio-skills/decisions.json"
        ledger = self.ledger()
        for text, holds in ((SHIP, SHIP), ("Ship, but tell support first.", "Ship, but tell support first."),
                            ("(b), for new orders only.", f"(b), for new orders only. Option (b): {SHIP}")):
            ledger["entries"][0]["recommendation"] = text  # as on a card written before recommendations were built
            path.write_text(json.dumps(ledger))
            self.assertIn(f"Holds: {holds} [", self.line(ident))
        ident = self.question("{}z", block="demo/a")
        ledger = self.ledger()
        ledger["entries"][-1]["options"] = [f"Ship on day {n}." for n in range(1, 27)]
        path.write_text(json.dumps(ledger))
        self.assertIn("Holds: Ship on day 26. [", self.line(ident))

    def test_a_choice_without_an_ask_says_whether_it_stands(self):
        self.start(task("a"))
        self.q_ok("freeze")
        ident = self.decided()
        self.assertIn(f"- {ident} The lead chose the faster way. Holds unless the owner vetoes it.",
                      self.line(ident, "a", "--decision", ident))
        self.decide("veto", ident, "--ruling", "Not that way.")
        self.assertIn(f"- {ident} The lead chose the faster way. Vetoed, do not rely on it: Not that way.", self.line(ident))

    def test_a_brief_sent_in_the_earlier_wording_stays_current_to_the_final_verdict(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        self.start(task("a", pathsAllowed=["result.txt"]), task("final", "verifier", dependsOn=["a"]))
        self.q_ok("freeze")
        ident = self.question("{}b")
        for name in ("a", "final"):
            brief = self.issued_before(name, "--decision", ident)
            self.assertIn(f"]: {ident}b\n", brief.read_text())
            self.ok("reserve", "--task", name)
            self.dispatch(name, "--brief", brief)
            self.assertNotIn("staleBrief", self.row(name)["history"][-1]["reservation"])
            if name == "a":
                self.finish("a")
                (self.root / "handoff.md").unlink()
                (self.root / "result.txt").write_text("integrated")
                self.integrate("a")
                candidate = self.commit("integrated result")
        self.finish("final", f"## Verification\nunit-test-verified\n\n## Target\nmain at {candidate}\n")
        (self.workspace / "parent.json").unlink()
        subprocess.run([sys.executable, "-B", SCRIPT, "import", "--root", self.root], env=self.env, check=True,
                       capture_output=True)
        self.ok("reconcile", "--entry", "--writer", "lead")
        self.assertNotIn("since the final brief", json.dumps(self.next()))
        self.decide("supersede", ident, "--by", self.question("{}a"))
        self.assertIn("rulings changed since the final brief", json.dumps(self.next()))

    def test_an_earlier_issue_is_current_after_a_newer_draft_until_its_ruling_changes(self):
        self.start(task("a"), task("b"))
        self.q_ok("freeze")
        ident = self.question("{}b")
        old = {name: self.issued_before(name, "--decision", ident) for name in ("a", "b")}
        for name in old:
            self.assertNotIn(f"{ident}b", self.q_ok("brief", "--task", name))
        self.dispatch("a", "--brief", old["a"])
        self.assertNotIn("staleBrief", self.row("a")["history"][-1]["reservation"])
        self.decide("supersede", ident, "--by", self.question("{}b"))
        self.assertIn("quotes criteria digest", self.refused("dispatch", "--task", "b", "--handle-id", "T-b",
                                                             "--brief", old["b"]))

    def test_a_brief_sent_with_the_recommendation_spelled_out_stays_current_until_its_ruling_changes(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        self.start(task("a"), task("b"), task("c"))
        self.q_ok("freeze")
        accepted = self.question("All recommended", link=False)
        cited = self.question("{}b")  # its brief also quotes the ask it came after
        ledger = self.ledger()
        ledger["entries"][-1]["after"] = [accepted]
        (self.root / ".nthplusio-skills/decisions.json").write_text(json.dumps(ledger))
        old = {name: self.issued_before(name, "--decision", cited, form=2) for name in ("a", "b", "c")}
        self.assertIn(f"Holds: (b) {SHIP} {BECAUSE} Option (b): {SHIP} [", old["a"].read_text())
        self.ok("reserve", "--task", "a")
        self.dispatch("a", "--brief", old["a"])
        self.assertIn(f"Holds: {SHIP} [", self.line(accepted, "b"))  # a newer draft, in today's wording
        self.dispatch("b", "--brief", old["b"])
        for name in ("a", "b"):
            self.assertNotIn("staleBrief", self.row(name)["history"][-1]["reservation"])
        self.decide("supersede", accepted, "--by", self.question("{}a"))
        self.assertIn("quotes criteria digest", self.refused("dispatch", "--task", "c", "--handle-id", "T-c",
                                                             "--brief", old["c"]))

    def test_a_changed_ruling_changes_the_digest_in_a_version_7_ledger(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        self.test_a_changed_ruling_changes_the_digest()

    def test_a_changed_ruling_changes_the_digest(self):
        self.start(task("a"))
        self.q_ok("freeze")
        digest = lambda *args: self.q_ok("brief", "--task", "a", *args).split("Criteria digest: ")[1].split()[0]
        ask, choice = self.question("{}b", block="demo/a"), self.decided()
        self.assertIn(f"Holds: {SHIP} [", self.line(ask))
        path = self.root / ".nthplusio-skills/decisions.json"
        seen = [digest("--decision", choice)]
        original = decisions.load(path)["entries"][0]["ruling"]

        def rule(ruling):
            ledger = decisions.load(path)
            ledger["entries"][0]["ruling"] = ruling
            decisions.save(path, ledger)

        for change in ({"text": f"{ask}a"}, {"text": "b"}, {"where": "a later reply"}):
            rule({**original, **change})
            seen.append(digest())
        rule(original)
        self.assertEqual(digest(), seen[0])
        self.decide("veto", choice, "--ruling", "Not that way.")
        seen.append(digest())
        self.decide("supersede", ask, "--by", self.question("{}b"))
        seen.append(digest())
        self.assertEqual(len(set(seen)), len(seen), seen)


class ReceivedBriefs(goals.GoalRuns):
    def test_the_same_text_issued_before_and_after_the_format_was_recorded_is_one_issue(self):
        self.begin("one")
        self.enter()
        self.observe()
        path = self.root / "dates.md"
        issue = ("brief", "--task", "dates", "--save-to", path)
        path.write_text(self.quality(*issue).stdout)
        file = self.workspace / "quality.json"
        record = json.loads(file.read_text())
        for brief in (record["briefs"]["dates"], *(b for drafts in record["issuedBriefs"]["dates"].values() for b in drafts)):
            brief.pop("blockFormat")
        file.write_text(json.dumps(record))
        self.assertEqual(self.quality(*issue).stdout, path.read_text())
        title = self.ok("reserve", "--task", "dates")["title"]
        worker = {**goals.WORKER, "handle": "T-one", "title": title, "state": "working", "archived": False,
                  "routes": ["transfer"], "collect": ["report"]}
        with_inboxes(self, worker, inboxes={"T-one": path})
        self.enter()
        self.ok("dispatch", "--task", "dates", "--handle-id", "T-one", "--route", "transfer", "--collect", "report",
                "--brief", path)
