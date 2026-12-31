"""Run with python3 -B -m unittest discover -s <this directory> -v.

The tests write the decisions ledger the way an editor does, by running this skill's copy of decisions.py as a
command, and run every command from a scratch directory outside the repository so the working directory does not
matter.
"""

from pathlib import Path
from functools import partial
import html
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

SKILL = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXAMPLE_PATH = SKILL / "assets" / "example-record.md"
EXAMPLE = EXAMPLE_PATH.read_text(encoding="utf-8")
BEFORE = FIXTURES / "record-before-ledger.md"
LAYOUTS = ("new", "version 7", "migrated")  # every ledger a project can have; the two others take version 8's forms
SCRIPT = SKILL / "scripts" / "record.py"
DECISIONS = SKILL / "scripts" / "decisions.py"
FORK_COMMANDS = ("decisions.py", "record.py")
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
from record import decisions_module, overview, parse, problems  # noqa: E402

DECISIONS_MODULE = decisions_module()



def two_options(question, first, second, because, why, now, **more):
    """The approval form of an ask: two options, each kept exactly as given, the first recommended."""
    flag = {"because": because, **({"gives_up": more.pop("gives_up")} if "gives_up" in more else {})}
    return {"template": "approval", "question": question, "why": why, "now": now,
            "options": [{"text": first, "recommended": flag}, {"text": second}], **more}


def ask(question):
    """An ask for a test that reads none of its fields but the question."""
    return two_options(question, "Yes, as planned.", "No, wait a week.", "The plan holds.",
                       "A lane asked before starting its next piece.", "Nothing has changed yet.")


def decided(choice, by, why, undo="Reverse it in the next change."):
    return {"template": "decided", "decided": choice, "by": by, "why": why, "undo": undo}


# The ask the tests read most closely, as an editor writes it on a form.
ID_LINK = two_options(
    "Which ID does a document's object link hold?",
    "Keep the column pointing at the Object, and add a separate reference to the source record.",
    "Change the column to hold the source-record ID, and update its key and every reader.",
    "The document stays linked to the shared Object.",
    "Lane 2 found the local column points at the Object, but the current system writes the source record's ID.",
    "2 of 32 documents are linked, and both hold source-record IDs.", gives_up="One more column to fill on write.")


def form_file(folder, form):
    path = folder / "form.json"
    path.write_text(json.dumps(form), encoding="utf-8")
    return path


def run(script, *args, cwd, check=True):
    done = subprocess.run([sys.executable, "-B", str(script), *map(str, args)], cwd=cwd, capture_output=True,
                          text=True, env={**os.environ, "GIT_CEILING_DIRECTORIES": str(Path(tempfile.gettempdir()).resolve())})
    if check and done.returncode != 0:
        raise AssertionError(f"{Path(script).name} {' '.join(map(str, args))} failed: {done.stderr or done.stdout}")
    return done


def version_7(ledger):
    """An empty ledger a project already keeps at version 7, which only migrate would move."""
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(json.dumps({"schemaVersion": 7, "published": None, "notesPublished": None, "links": [],
                                  "nextId": 1, "entries": []}), encoding="utf-8")


class Scratch(unittest.TestCase):
    """A scratch directory outside the repository, and an editor's ledger in it: a new project's, which is version 8,
    unless LAYOUT says the project keeps a version 7 one."""

    LAYOUT = "new"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.ledger = self.tmp / "decisions.json"
        self.begin(self.ledger)

    def begin(self, ledger):
        """Put at ledger what this class's project starts with."""
        if self.LAYOUT == "version 7":
            version_7(ledger)

    def use(self, layout):
        """Point at a ledger of its own: a new project's, a version 7 one, or one migrated to version 8."""
        self.ledger = self.tmp / layout.replace(" ", "-") / "decisions.json"
        if layout != "new":
            version_7(self.ledger)
        if layout == "migrated":
            self.decide("migrate")

    def answer(self, ident, words, *args):
        """Record the owner's words on a shown ask. Beside words that are not just a pick, a version 8 ledger takes
        what the reference says: the reading, then the showing of its line."""
        reads = DECISIONS_MODULE.in_records(self.ledger)
        flags = ["--choice", "other", "--holds", "What the owner said holds."] if reads else []
        self.decide("answer", ident, "--source", "owner", "--ruling", words, *args, *flags)
        if reads:
            self.decide("shown", ident, "--where", "reply 2")

    def rewrite(self, ident, change):
        """Change what the ledger holds for one decision by hand, in its record or in the one file."""
        if DECISIONS_MODULE.in_records(self.ledger):
            file = self.ledger.with_suffix("") / f"{ident}.json"
            record = json.loads(file.read_text(encoding="utf-8"))
            change(record, record["ask"])
            file.write_text(json.dumps(record), encoding="utf-8")
            return
        ledger = json.loads(self.ledger.read_text(encoding="utf-8"))
        entry = next(e for e in ledger["entries"] if e["id"] == ident)
        change(entry, entry)
        self.ledger.write_text(json.dumps(ledger), encoding="utf-8")

    def decide(self, *args, ledger=None):
        """Run decisions.py as an editor does and return what it printed."""
        return run(DECISIONS, *args, "--ledger", ledger or self.ledger, cwd=self.tmp).stdout.strip()

    def submit(self, form, *args, ledger=None):
        """Save a filled form as a new decision and return its id."""
        return self.decide("submit", form_file(self.tmp, form), *args, ledger=ledger)

    def revise(self, ident, change):
        """Put a changed form of a card the owner has not seen in its place."""
        form = json.loads(self.decide("new", "--from", ident))
        change(form)
        self.decide("edit", ident, form_file(self.tmp, form))

    def standard_ledger(self):
        """An open ask that blocks something, one that blocks nothing, a standing choice, an answered ask, a
        vetoed choice and a withdrawn ask. The blocking ask is added second, so order comes from blocks."""
        self.submit(two_options(
            "Should bars change from 4 cards to 6 that snap only to 0, 1 or 6?",
            "Keep 4 cards and the current snapping.", "Change to 6 cards.", "Treat a change as its own later piece.",
            "The design reference uses 6 and the meetings give 4, 6 and 7 at different times.",
            "Bars are authored at 4 cards and snap to 0, 1 or 4 and up.",
            gives_up="The reference and the app keep differing until the owner rules."))
        self.submit({**ID_LINK, "blocks": ["lane 2 write-back"]})
        self.submit(decided("One active Book per Spine", "the editor", "a Spine shows one Book at a time for now.",
                            "Allow more in the definition format."), "--at", "2026-11-03T09:00:00-06:00")
        reset = self.submit(two_options(
            "Do saved layouts survive a local reset?", "No: a reset clears them.",
            "Yes: the reset script restores them.", "Promote the ones that matter into the baseline.",
            "Lane 1 asked while writing the reset script.",
            "A local reset rebuilds the database from the stored baseline.",
            gives_up="Existing saved collections need a one-time export first.", blocks=["lane 1 reset script"]))
        self.decide("shown", reset, "--where", "https://example.org/threads/T-orchestrator/3")
        self.answer(reset, "Approved as recommended. Layouts that matter go into the baseline.",
                    "--at", "2026-11-05T10:00:00-06:00", "--where", "https://example.org/threads/T-orchestrator")
        row = self.submit(decided("One source row to many entries", "research",
                                  "yes, a source row may map to several entries (meeting 10-30, 06:34)."))
        self.decide("veto", row, "--ruling", "No: a source row maps to exactly one entry.",
                    "--at", "2026-11-06T09:00:00-06:00")
        post = self.submit(ask("Should the editor post a follow-up to the architect?"))
        self.decide("withdraw", post, "--reason", "Already answered by the owner's drum ruling. No further posts.",
                    "--at", "2026-11-02T09:00:00-06:00")

    def page(self, record=EXAMPLE_PATH):
        out = self.tmp / "overview.html"
        run(SCRIPT, "overview", record, out, "--ledger", self.ledger, cwd=self.tmp)
        return out.read_text(encoding="utf-8")

    def check(self, record=EXAMPLE_PATH):
        return run(SCRIPT, "check", record, "--ledger", self.ledger, cwd=self.tmp, check=False)

    def record_file(self, text):
        path = self.tmp / "record.md"
        path.write_text(text, encoding="utf-8")
        return path


# The ids the example record cites, as a ledger holds them once its decisions are recorded.
HELD = {"entries": [{"id": f"D{n}", "status": "answered"} for n in range(1, 7)]}


def check_text(text, ledger=HELD):
    return problems(parse(text), ledger)


def panel(page, key):
    return re.search(rf'<section id="{key}".*?</section>', page, re.S).group()


def card_on_page(page, ident):
    """One open ask as the Needs the owner tab draws it."""
    return re.search(rf'<details class="decision" id="decision-{ident}">.*?</details>', page, re.S).group()


def seen(fragment):
    """The text a reader sees in a piece of the page."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


class RecordFormat(unittest.TestCase):
    """What record.py check says about the record's own Markdown."""

    def test_example_record_passes(self):
        self.assertEqual(check_text(EXAMPLE), [])

    def test_dropdown_chip_in_a_table_fails(self):
        found = check_text(EXAMPLE.replace("| Held |", "| {{dropdown:Idle|*Held:yellow}} |"))
        self.assertTrue(any("dropdown chip inside a table under Lanes" in p for p in found), found)

    def test_done_rows_need_a_date_and_a_where(self):
        found = check_text(EXAMPLE.replace("| 2026-11-04 | Other | Lane 3 started ticket 96 | Lane 3 |",
                                           "| Nov 4 | Other | Lane 3 started ticket 96 |  |"))
        self.assertEqual(len(found), 2, found)
        self.assertTrue(any('date "Nov 4"' in p for p in found))
        self.assertTrue(any("empty Where" in p for p in found))

    def test_unknown_history_kind_is_named(self):
        found = check_text(EXAMPLE.replace("| Other |", "| Approved |"))
        self.assertTrue(any("Kind must be" in p for p in found), found)

    def test_missing_section_and_last_updated(self):
        found = check_text(EXAMPLE.replace("### Decisions", "### Parked").replace("Last updated: 2026-11-05", ""))
        self.assertTrue(any(p.startswith("missing section: Decisions") for p in found), found)
        self.assertIn("no `Last updated: YYYY-MM-DD` line", found)

    def test_items_inside_code_blocks_are_ignored(self):
        text = EXAMPLE.replace("### Decisions\n", "### Decisions\n\n```markdown\n- [ ] **Example only?**\n```\n")
        self.assertEqual(check_text(text), [])

    def test_template_fails_until_filled(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = run(SCRIPT, "check", SKILL / "assets" / "tracking-document.template.md", "--ledger",
                      Path(tmp) / "decisions.json", cwd=tmp, check=False)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("FAIL", bad.stdout)


class DecisionForms(unittest.TestCase):
    """Outside the Decisions and old sections, check fails on a decision written in any of the forms the run's
    acceptance check names, and lets through what only refers to a decision by an id the ledger holds."""

    LANE_ITEM = "- [x] **Lane 3:** ticket 60 delivered at `084daf3`, hosted CI green.\n"
    DONE_ROW = "| 2026-11-04 | Other | Lane 3 started ticket 96 | Lane 3 |\n"

    def under_lane_work(self, form, ledger=HELD):
        return check_text(EXAMPLE.replace(self.LANE_ITEM, self.LANE_ITEM + "\n" + form + "\n"), ledger)

    def test_each_form_the_verifier_listed_fails(self):
        for form in ["- [x] Dana chose spaces over tabs (2026-12-14)", "- Owner said yes to one active Book",
                     "- Ship Friday, says Dana", "- [ ] Waiting on the owner: ship Friday", "- [ ] Question: ship Friday",
                     "- [ ] Ask: ship Friday", "- [ ] Pending owner: ship Friday", "- [ ] Recommend shipping Friday",
                     "- [ ] Ship Friday?!", "- [ ] Ship Friday\uff1f", "- [ ] D12 - Ship Friday", "- [ ] (D12) Ship Friday",
                     "- [ ] **D2** Ship Friday", "### Waiting on the owner", "### Owner rulings",
                     "##### Open questions", "<details><summary>Ship Friday?</summary>yes</details>",
                     "| Ship Friday? | open |", "> Dana agreed to ship Friday", "1. Accepted: ship Friday"]:
            with self.subTest(form=form):
                found = self.under_lane_work(form)
                self.assertTrue(found, form)
                self.assertTrue(all("decisions.py new --template" in p for p in found), found)

    def test_a_ruling_under_an_owner_heading_fails_on_both_lines(self):
        found = self.under_lane_work("### Owner rulings\n\n- ship Friday approved")
        self.assertTrue(any('"Owner rulings"' in p for p in found), found)
        self.assertTrue(any('"ship Friday approved"' in p and "citing the decision's id" in p for p in found), found)

    def test_a_heading_that_names_a_decision_fails(self):
        for heading in ["#### The release approval", "### Notes for the owner", "##### Last veto"]:
            with self.subTest(heading=heading):
                found = self.under_lane_work(heading)
                self.assertTrue(any("is a heading that names a decision" in p for p in found), found)
        self.assertEqual(self.under_lane_work("#### Export notes"), [])
        self.assertEqual(self.under_lane_work("#### Lane rules"), [])

    def test_false_positives_pass(self):
        for form in ["~~~\n- Ship Friday?\n~~~", "~~~markdown\n- Ship Friday?\n```\n- Still code?\n~~~",
                     "- [ ] **Lane 2:** what does `x?.y` do"]:
            with self.subTest(form=form):
                self.assertEqual(self.under_lane_work(form), [])

    def test_references_by_a_held_id_and_web_addresses_pass(self):
        for form in ["- [ ] **Lane 4:** export held on D4.", "- [ ] **Lane 4:** export waits on D4.",
                     "- [ ] **Lane 4:** spec at https://example.org/spec?id=3",
                     "- [ ] **Lane 4:** see [the spec](https://example.org/spec?id=3)",
                     "- [ ] **Lane 4:** the owner approved D3, so export starts"]:
            with self.subTest(form=form):
                self.assertEqual(self.under_lane_work(form), [])

    def test_a_delivery_row_that_says_approved_passes(self):
        row = "| 2026-11-06 | Delivery | Review approved the export. CI green | [x](https://e.org/c/1) |\n"
        self.assertEqual(check_text(EXAMPLE.replace(self.DONE_ROW, row + self.DONE_ROW)), [])
        other = row.replace("| Delivery |", "| Other |")
        self.assertTrue(check_text(EXAMPLE.replace(self.DONE_ROW, other + self.DONE_ROW)))

    def test_a_cited_id_the_ledger_lacks_fails(self):
        only_d1 = {"entries": [{"id": "D1", "status": "answered"}]}
        found = self.under_lane_work("- [ ] **Lane 4:** export held on D4.", only_d1)
        self.assertEqual(len(found), 1, found)
        self.assertIn("cites D4, which the decisions ledger does not hold", found[0])
        self.assertTrue(any("cites D1" in p for p in check_text(EXAMPLE, {"entries": []})))

    def test_a_verb_with_an_unheld_id_still_fails(self):
        found = self.under_lane_work("- [ ] **Lane 4:** the owner approved D9", HELD)
        self.assertTrue(any("cites D9" in p for p in found) and any("states a ruling" in p for p in found), found)

    def test_only_the_formats_title_may_name_a_decision(self):
        title = "# layout-rebuild: work done and remaining"
        self.assertEqual(check_text(EXAMPLE.replace(title, "# decision-ledger: work done and remaining")), [])
        self.assertTrue(check_text(EXAMPLE.replace(title, "# Decision log for Dana")))

    def test_a_label_inside_wrapping_still_opens_the_line(self):
        for form in ["- (Pending) ship Friday", "- <b>Owners</b>: Dana", "- **[Recommend]** shipping Friday"]:
            with self.subTest(form=form):
                found = self.under_lane_work(form)
                self.assertTrue(any("opens with a decision's id or label" in p for p in found), found)

    def test_only_the_exact_lanes_header_under_lanes_is_exempt(self):
        header = "| Lane | Worker | Branch | State | Now |\n| --- | --- | --- | --- | --- |\n"
        self.assertIn(header, EXAMPLE)
        # A document from before the rename keeps its Owner header, whose word is also a decision keyword.
        legacy = EXAMPLE.replace("| Lane | Worker |", "| Lane | Owner |")
        self.assertEqual(check_text(legacy), [])
        old_header = header.replace("Worker", "Owner")
        wider = legacy.replace(old_header, "| Lane | Owner | Branch | State | Now | Notes |\n"
                                          "| --- | --- | --- | --- | --- | --- |\n")
        self.assertTrue(any('"| Lane | Owner' in p and "opens with a decision's id or label" in p
                            for p in check_text(wider)), check_text(wider))
        elsewhere = self.under_lane_work(old_header + "| 4, export | T-lane-4 | layout-export | Idle | Not started |")
        self.assertTrue(any('"| Lane | Owner' in p and "opens with a decision's id or label" in p for p in elsewhere),
                        elsewhere)

    def test_a_question_mark_in_a_link_target_passes(self):
        self.assertEqual(self.under_lane_work("- [ ] **Lane 4:** see [docs](docs/a.md?x=1)"), [])
        self.assertTrue(self.under_lane_work("- [ ] **Lane 4:** see [docs?](docs/a.md)"))

    LABELS = ["Decision", "Decisions", "Decided", "Question", "Questions", "Open questions", "Ask", "Asks",
              "Recommend", "Recommended", "Recommendation", "Ruling", "Rulings", "Ruled", "Waiting on", "Pending",
              "Owner", "Owners", "Approved", "Vetoed", "Veto", "Option", "Options", "Holding up", "Needs",
              "Answered by research", "Open to veto"]
    VERBS = ["chose", "chosen", "decided", "ruled", "approved", "agreed", "accepted", "vetoed", "signed off", "said",
             "says"]
    HEADING_WORDS = ["owner", "owners", "ruled", "ruling", "rulings", "question", "questions", "decision",
                     "decisions", "decided", "ask", "asks", "asked", "veto", "vetoes", "vetoed", "approval",
                     "approvals"]

    def test_every_label_opens_a_decision_even_beside_a_held_id(self):
        # A held id on the line lets a ruling verb through, so here only the label can fail the line.
        for label in self.LABELS:
            for form in [f"- {label}: ship Friday, see D1", f"- [ ] **{label}** the Friday ship, see D1"]:
                with self.subTest(form=form):
                    found = self.under_lane_work(form)
                    self.assertTrue(any("opens with a decision's id or label" in p for p in found), found)
        self.assertEqual(self.under_lane_work("- [ ] **Lane 4:** the export needs D1 first"), [])

    def test_every_ruling_verb_fails_without_a_held_id(self):
        for verb in self.VERBS:
            with self.subTest(verb=verb):
                found = self.under_lane_work(f"- [ ] **Lane 4:** Dana {verb} the Friday ship")
                self.assertTrue(any(f'states a ruling ("{verb}")' in p for p in found), found)

    def test_every_word_that_names_a_decision_fails_a_heading(self):
        # The held id keeps the verb rule out, so only the heading rule can fail the line.
        for word in self.HEADING_WORDS:
            with self.subTest(word=word):
                found = self.under_lane_work(f"#### Notes on the {word}, see D1")
                self.assertTrue(any("is a heading that names a decision" in p for p in found), found)

    def test_a_delivery_row_outside_done_that_states_a_ruling_fails(self):
        lane = ("| 3, look | [T-lane-3](https://example.org/threads/T-lane-3) | layout-rebuild-look | Working | "
                "Header walk, ticket 60 |\n")
        self.assertIn(lane, EXAMPLE)
        row = "| 4, export | T-lane-4 | layout-export | Delivery | Dana approved the export |\n"
        found = check_text(EXAMPLE.replace(lane, lane + row))
        self.assertTrue(any('states a ruling ("approved")' in p for p in found), found)

    def test_a_ruling_row_under_done_is_reported_once_with_its_move(self):
        row = "| 2026-11-04 | Ruling | Dana approved one active Book | Lane 3 |\n"
        found = check_text(EXAMPLE.replace(self.DONE_ROW, row + self.DONE_ROW))
        self.assertEqual(len(found), 1, found)
        self.assertIn("rulings are in the ledger", found[0])

    def test_a_record_made_from_the_template_passes(self):
        text = (SKILL / "assets" / "tracking-document.template.md").read_text(encoding="utf-8")
        text = text.replace("<YYYY-MM-DD>", "2026-12-14")
        text = re.sub(r"<[^<>\n]+>", "filled", text)
        self.assertEqual(check_text(text, {"entries": []}), [])


class OneHome(Scratch):
    """Every decision is an entry in the ledger, written with decisions.py, and record.py reads it through its
    own copy of decisions.py."""

    def test_page_shows_what_the_editor_wrote_to_the_ledger(self):
        self.assertIn("Nothing waits on the owner.", self.page())
        self.submit({**ID_LINK, "blocks": ["lane 2 write-back"]})
        page = self.page()
        self.assertIn("Which ID does a document&#x27;s object link hold?", panel(page, "overview"))
        self.assertIn("2 of 32 documents are linked", panel(page, "needs"))
        self.assertEqual(self.check().returncode, 0, self.check().stdout)

    def test_status_and_overview_report_publication_until_receipted(self):
        self.submit(ID_LINK)
        url = "https://example.org/decisions"
        self.decide("publish", url)
        stale = json.loads(self.decide("publication"))
        self.assertFalse(stale["ready"])
        status = self.tmp / "status.json"
        status.write_text(json.dumps({"schema_version": 3, "tasks": []}))
        view = json.loads(run(SCRIPT, "run", status, "--ledger", self.ledger, cwd=self.tmp).stdout)
        self.assertEqual(view["publication"], stale)
        page = self.page()
        self.assertIn("decisions page is out of date", page)
        for private in ("decisions.py", stale["revision"], str(self.tmp), url):
            self.assertNotIn(private, page)
        checked = self.check()
        self.assertEqual(checked.returncode, 1)
        self.assertNotIn("PASS", checked.stdout)
        self.assertIn(stale["action"], checked.stderr)
        self.decide("publish", url, "--revision", stale["revision"])
        record = json.loads(run(SCRIPT, "parse", EXAMPLE_PATH, "--ledger", self.ledger, cwd=self.tmp).stdout)
        self.assertTrue(record["decisions"]["publication"]["ready"])
        self.assertEqual(self.check().returncode, 0)
        self.assertNotIn("decisions page is out of date", self.page())
        self.assertIn(url, self.page())

    def test_run_uses_the_status_repositorys_configured_document_policy(self):
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        folder = repo / ".nthplusio-skills"
        folder.mkdir()
        settings = {"ledger": "decisions-team.json", "publication": "document"}
        (folder / "config.json").write_text(json.dumps({"schema_version": 1, "sections": {"decisions": settings}}))
        self.begin(folder / "decisions-team.json")
        run(DECISIONS, "submit", form_file(self.tmp, ID_LINK), cwd=repo)
        status = repo / "status.json"
        status.write_text(json.dumps({"schema_version": 3, "tasks": []}))
        view = json.loads(run(SCRIPT, "run", status, cwd=self.tmp).stdout)
        self.assertFalse(view["publication"]["ready"])
        self.assertEqual(view["publication"], json.loads(run(DECISIONS, "publication", cwd=repo).stdout))

    def test_default_ledger_is_the_repositorys_from_any_directory(self):
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        (repo / "docs").mkdir()
        self.begin(repo / ".nthplusio-skills" / "decisions.json")
        run(DECISIONS, "submit", form_file(self.tmp, ask("Ship on Friday?")), cwd=repo / "docs")
        self.assertTrue((repo / ".nthplusio-skills" / "decisions.json").exists())
        pages = []
        for cwd, extra in ((repo / "docs", []), (repo, []),
                           (self.tmp, ["--ledger", repo / ".nthplusio-skills" / "decisions.json"])):
            out = self.tmp / f"page-{len(pages)}.html"
            run(SCRIPT, "overview", EXAMPLE_PATH, out, *extra, cwd=cwd)
            pages.append(out.read_text(encoding="utf-8"))
        self.assertIn("Ship on Friday?", pages[0])
        self.assertEqual(pages[0], pages[1])
        self.assertEqual(pages[0], pages[2])

    def test_outside_a_repository_without_ledger_names_the_flag(self):
        done = run(SCRIPT, "check", EXAMPLE_PATH, cwd=self.tmp, check=False)
        self.assertEqual(done.returncode, 1)
        self.assertIn("--ledger", done.stdout + done.stderr)

    def test_a_ledger_decisions_py_refuses_fails_the_check(self):
        self.submit(ask("Ship on Friday?"))
        self.rewrite("D1", lambda entry, _: entry.update(status="maybe"))
        done = self.check()
        self.assertEqual(done.returncode, 1)
        self.assertIn("status", done.stdout)
        self.assertIn("D1.json" if self.LAYOUT == "new" else "entries[0]", done.stdout)
        failed = run(SCRIPT, "overview", EXAMPLE_PATH, self.tmp / "o.html", "--ledger", self.ledger, cwd=self.tmp,
                     check=False)
        self.assertEqual(failed.returncode, 1)
        self.assertFalse((self.tmp / "o.html").exists())

    def test_a_second_ledger_inside_a_repository_is_refused(self):
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        own = repo / ".nthplusio-skills" / "decisions.json"
        self.begin(own)
        for command in (["check", EXAMPLE_PATH], ["parse", EXAMPLE_PATH], ["overview", EXAMPLE_PATH, self.tmp / "o.html"]):
            with self.subTest(command=command[0]):
                done = run(SCRIPT, *command, "--ledger", repo / "docs" / "decisions.json", cwd=self.tmp, check=False)
                self.assertEqual(done.returncode, 1)
                self.assertIn(str(own.resolve()), done.stdout + done.stderr)
        self.assertFalse((self.tmp / "o.html").exists())
        self.submit(ask("Bars?"), ledger=own)
        self.assertEqual(run(SCRIPT, "check", EXAMPLE_PATH, "--ledger", own, cwd=self.tmp, check=False).returncode, 1)
        (own.parent / "config.json").write_text(json.dumps(
            {"schema_version": 1, "sections": {"decisions": {"publication": "file"}}}))
        self.assertEqual(run(SCRIPT, "check", EXAMPLE_PATH, "--ledger", own, cwd=self.tmp).returncode, 0)
        self.submit(ask("Bars?"))
        self.assertEqual(self.check().returncode, 0)  # a project in no repository keeps its ledger anywhere

    def test_record_py_reads_through_its_own_copy(self):
        skill = self.tmp / "tracking-projects"
        shutil.copytree(SKILL, skill, ignore=shutil.ignore_patterns("__pycache__", "evals"))
        copy = skill / "scripts" / "decisions.py"
        copy.write_text(copy.read_text(encoding="utf-8").replace(
            "    path = Path(path)\n    ledger = stored(path)",
            "    raise Refusal('read by the sibling copy')\n    path = Path(path)\n    ledger = stored(path)",
            1), encoding="utf-8")
        done = run(skill / "scripts" / "record.py", "check", EXAMPLE_PATH, "--ledger", self.ledger, cwd=self.tmp,
                   check=False)
        self.assertIn("read by the sibling copy", done.stdout)
        self.assertEqual(list(skill.rglob("__pycache__")), [])

    def test_copies_match_decision_needed(self):
        owner = SKILL.parent / "decision-needed"
        if not owner.exists():
            self.skipTest("decision-needed is not installed beside this skill")
        for path in ("scripts/decisions.py", "assets/decisions.schema.json"):
            with self.subTest(path=path):
                self.assertEqual((SKILL / path).read_bytes(), (owner / path).read_bytes())

    def test_running_leaves_no_bytecode_in_the_skill(self):
        self.standard_ledger()
        self.page()
        self.assertEqual(list(SKILL.rglob("__pycache__")), [])


class NoSecondCopy(Scratch):
    """The record holds no decision an editor could change apart from the ledger."""

    def test_record_written_before_the_ledger_names_each_decision_and_its_move(self):
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                self.use(layout)
                done = self.check(BEFORE)
                self.assertEqual(done.returncode, 1)
                self.moves_named(done.stdout.splitlines(), flags=layout == "version 7")

    def moves_named(self, lines, flags):
        """flags: whether the ledger is one that takes a closed decision as flags, without a form."""
        def about(title):
            found = [l for l in lines if title in l]
            self.assertEqual(len(found), 1, (title, lines))
            return found[0]

        self.assertRegex(about("Which ID does a document"),
                         r"decisions\.py new --template choice > <form file>, fill .*blocks \"<.*decisions\.py submit ")
        self.assertIn('fill question "Should bars change', about("Should bars change"))
        self.assertRegex(about("One source row to many entries"), r"new --template decided .*decisions\.py submit <form file> --at 2026-11-05")
        self.assertRegex(about("One active Book per Spine"), r"new --template decided .*decisions\.py submit <form file> --at 2026-11-05")
        self.assertIn("summary line", about("Waiting on the owner"))
        ruling = about("The owner approved building ticket 96")
        self.assertRegex(ruling, r"decisions\.py answer <id> --at 2026-11-04")
        if flags:
            # a closed decision goes in as one row, with none of a card's fields
            self.assertRegex(about("Do saved layouts survive"), r"run decisions\.py import --question \"Do saved layouts survive a local reset\?\" --ruling \"<[^<>]+>\" --at 2026-11-05T12:00:00\+00:00 --where ")
            self.assertRegex(about("Sign out"), r"run decisions\.py import --question \"Sign out\" --ruling ")
            for title in ("Do saved layouts survive", "Sign out", "Follow-up post to the architect"):
                self.assertNotRegex(about(title), r"decisions\.py (new|submit|shown|answer|withdraw)")
            self.assertRegex(about("Follow-up post to the architect"), r"run decisions\.py import --question \"Follow-up post to the architect\" --withdrawn \"<[^<>]+>\" --at ")
            self.assertRegex(ruling, r"decisions\.py import --question .* --ruling .* --at 2026-11-04")
            self.assertNotIn("--choice", ruling)
        else:
            for title in ("Do saved layouts survive", "Sign out"):
                self.assertRegex(about(title), r"new --template direction > <form file>, fill words .*holds .*"
                                               r"decisions\.py import <form file> --at 2026-11-05.*decisions\.py shown ")
            self.assertRegex(about("Follow-up post to the architect"),
                             r"new --template choice .*decisions\.py import <form file> --withdrawn ")
            self.assertNotIn("import --question", "".join(lines))
            self.assertRegex(ruling, r"--choice <a letter, or other> --holds .*new --template direction")

    def test_printed_moves_name_fields_and_send_sources_to_the_notes_file(self):
        lines = self.check(BEFORE).stdout.splitlines()
        self.assertFalse([l for l in lines if "--card" in l], lines)
        move = next(l for l in lines if "Which ID does a document" in l)
        said = dict(re.findall(r'(\w+) "<([^<>]+)>"', move))
        for name, field in [("why", "Context"), ("now", "Context"), ("options", "Option"),
                            ("recommended", "Recommendation"), ("recommended", "Why"), ("blocks", "Holding up")]:
            with self.subTest(name=name):
                self.assertIn(field, said[name])
        self.assertRegex(move, r"then decisions\.py notes <the id it printed>; put its Sources checked in the notes file")
        choice = next(l for l in lines if "One active Book per Spine" in l)
        self.assertRegex(choice, r'fill decided "One active Book per Spine", by "<[^<>]+>", why "<[^<>]+>", undo ')
        self.assertNotIn("decisions.py notes", choice)  # the item names no sources
        self.assertIn("decisions.py notes", next(l for l in lines if "One source row to many entries" in l))
        open_ask = BEFORE.read_text(encoding="utf-8").replace("Which ID does a document's object link hold?",
                                                              "The ID a document's object link holds")
        self.assertNotEqual(open_ask, BEFORE.read_text(encoding="utf-8"))
        moved = self.check(self.record_file(open_ask)).stdout  # submit refuses an ask that is not a question
        self.assertIn('fill question "<The ID a document\'s object link holds, as a question', moved)

    def follow(self, line):
        """Do the move one line of check prints: run each command it names and, where it says fill, fill those
        fields of the form the command printed. Returns the id the move saved or changed."""
        move = re.search(r", run (decisions\.py .*?)(?:; (?:put its Sources|then delete it)|, then show the owner)",
                         line)
        self.assertIsNotNone(move, line)
        path, ident = self.tmp / "form.json", None
        for step in move.group(1).split(", then "):
            command, _, fields = step.partition(", fill ")
            command = command.split(" (")[0]

            def blank(m):
                text = m.group(1)
                if text == "form file":
                    return shlex.quote(str(path))
                if text == "the id it printed":
                    return ident
                if text.startswith("when"):
                    return "2026-11-01T12:00:00+00:00"
                return shlex.quote("filled in")

            args = shlex.split(re.sub(r'"?<([^<>]+)>"?', blank, command.replace("> <form file>", "") if fields
                                      else command))[1:]
            printed = self.decide(*args)
            if args[0] in ("submit", "import"):
                ident = printed
            if fields:
                self.assertEqual(args[0], "new", line)
                form = json.loads(printed)
                ident = args[2] if args[1] == "--from" else ident
                for name, value in re.findall(r'(\w+) "([^"]*)"', fields):
                    if name == "options" and args[1] == "--template":
                        form["options"] = [{"text": "Keep it as it is.", "then": "Nothing moves."},
                                           {"text": "Change it.", "then": "Every reader moves."}]
                    elif name == "options":
                        if form["template"] == "choice":
                            for option in form["options"]:
                                option["then"] = "Filled in."
                    elif name == "recommended":
                        form["options"][0]["recommended"] = {"because": "It loses nothing."}
                        form.pop("no_recommendation", None)
                    else:
                        self.assertIn(name, form, line)
                        if value.startswith("<what now holds about "):
                            title = value.removeprefix("<what now holds about ").removesuffix(", in one sentence>")
                            value = f"What holds for {title.rstrip('?.')}."
                        elif value.startswith("<") and "as a question" in value:
                            value = value[1:].split(",")[0] + "?"
                        elif value.startswith("<"):
                            value = ["a lane"] if name == "blocks" else "Filled in."
                        form[name] = value
                path.write_text(json.dumps(form), encoding="utf-8")
        return ident

    def entries(self):
        return json.loads(self.decide("list", "--json"))

    def test_every_printed_move_is_a_form_command_that_saves_the_decision(self):
        """Every command check prints for a decision is one decisions.py still takes: an open one is written on a
        form, never passed as card flags, and doing what the line says saves it."""
        old = self.check(BEFORE).stdout
        written = EXAMPLE.replace("### Lane work", "### Needs the owner\n\nShip Friday?\n\n### Lane work\n\n"
                                  "- [ ] Ask: ship Friday, held on D9")
        said = self.check(self.record_file(written)).stdout
        self.ledger = self.tmp / "old" / "decisions.json"
        self.ledger.parent.mkdir()
        before_fields = {"recommendation": "Ship Friday.", "options": ["(a) Backfill first.", "(b) Ship now."],
                         "card": "**Ship on Friday?**\n", "blocks": [], "status": "open", "ruling": None,
                         "withdrawn": None, "added": "2026-12-01T09:00:00+00:00", "kind": "ask"}
        self.ledger.write_text(json.dumps({"schemaVersion": 1, "published": None, "nextId": 3, "entries": [
            {**before_fields, "id": "D1", "question": "Ship on Friday?", "shown": None},
            {**before_fields, "id": "D2", "question": "Ship on Monday?",
             "shown": {"at": "2026-12-01T10:00:00+00:00", "where": "thread 3"}}]}), encoding="utf-8")
        legacy = self.check().stdout
        printed = "\n".join([old, said, legacy])
        self.assertNotRegex(printed, r"decisions\.py add\b")
        self.assertNotRegex(printed, r"--(recommend|recommendation|no-recommendation|because|option|step|why|now|example|"
                                     r"tradeoff|if-wait)\b")
        self.assertLessEqual(set(re.findall(r"decisions\.py ([a-z]+)", printed)),
                             {"new", "submit", "edit", "replace", "import", "answer", "veto", "notes", "card",
                              "shown"})
        templates = set(re.findall(r"new --template ([a-z|]+)", said))
        self.assertEqual(templates, {"choice|approval|action|decided"})
        for template in templates.pop().split("|"):
            self.assertEqual(json.loads(self.decide("new", "--template", template))["template"], template)

        for line in legacy.splitlines():
            if "recorded before cards had fields" in line:
                self.follow(line)
        saved = {e["id"]: e for e in self.entries()}
        self.assertEqual({ident: (e["status"], e["legacy"]) for ident, e in saved.items()},
                         {"D1": ("open", False), "D2": ("superseded", True), "D3": ("open", False)})
        self.assertEqual(self.check().returncode, 0, self.check().stdout)

        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                self.use(layout)
                moves = [line for line in self.check(BEFORE).stdout.splitlines() if ", run decisions.py " in line]
                self.assertEqual(len(moves), 8, moves)
                for line in moves:
                    ident = self.follow(line)
                    self.assertIn(ident, [e["id"] for e in self.entries()])

    def test_a_legacy_ask_on_a_migrated_ledger_gets_its_fields_by_the_printed_move(self):
        self.ledger.write_text(json.dumps({"schemaVersion": 1, "published": None, "nextId": 2, "entries": [
            {"id": "D1", "kind": "ask", "question": "Ship on Friday?", "recommendation": "Ship Friday.",
             "options": ["(a) Backfill first.", "(b) Ship now."], "card": "**Ship on Friday?**\n", "blocks": [],
             "status": "open", "ruling": None, "withdrawn": None, "shown": None,
             "added": "2026-12-01T09:00:00+00:00"}]}), encoding="utf-8")
        self.decide("link", "Archive", "https://example.test/archive")  # the first save rewrites version 1
        self.decide("migrate")
        line, = [l for l in self.check().stdout.splitlines() if "recorded before cards had fields" in l]
        self.follow(line)
        self.assertEqual(self.check().returncode, 0, self.check().stdout)

    def test_the_done_row_message_records_a_ruling_each_ledger_takes(self):
        record = self.record_file(EXAMPLE.replace("| 2026-11-04 | Other |", "| 2026-11-04 | Ruling |"))
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                self.use(layout)
                asked = self.submit(ID_LINK)
                self.decide("shown", asked, "--where", "reply 1")
                standing = self.submit(decided("One active Book per Spine", "the editor", "one shows at a time."))
                line, = [l for l in self.check(record).stdout.splitlines() if "rulings are in the ledger" in l]

                def command(pattern, ident):
                    text = re.search(pattern, line)[1]
                    for name, value in {"<id>": ident, "<message>": "message-2", "<their words>": "Yes, and backfill.",
                                        "<a letter, or other>": "a", "<what now holds>": "The link stays.",
                                        "<that reply>": "reply 2", "<when>": "2026-11-04T12:00:00+00:00"}.items():
                        text = text.replace(f'"{name}"', name).replace(name, shlex.quote(value))
                    return shlex.split(text)

                flags = []
                if "also take " in line:
                    flags = command(r"also take (--choice .*?--holds \S+(?: \S+)*?\")", asked)
                self.decide(*command(r"decisions\.py (answer <id> .*?<their words>)", asked), *flags)
                if flags:
                    self.decide(*command(r"run decisions\.py (shown <id> --where <that reply>)", asked))
                self.decide(*command(r" or (veto <id> .*?<their words>)", standing))
                self.assertEqual([e["status"] for e in self.entries()], ["answered", "vetoed"])
                self.assertNotIn("to confirm", self.decide("summary"))
                self.assertEqual(layout != "version 7", bool(flags), line)

    def commands(self, text, layout):
        """The decisions.py arguments of each command line in a bash block of the text. A version 7 ledger takes
        an answer without the reading's flags and shows no line for it, as the text says."""
        for line in text.replace("\\\n", " ").splitlines():
            if line.startswith("python3 -B $D "):
                args = shlex.split(line, comments=True)[3:]
                if layout == "version 7":
                    for flag in ("--choice", "--holds"):
                        if flag in args:
                            del args[args.index(flag):args.index(flag) + 2]
                    if args[0] == "shown" and "owner" in line:
                        continue
                yield args

    def test_the_commands_the_references_give_record_each_ruling_on_each_ledger(self):
        examples = (SKILL / "references" / "examples.md").read_text(encoding="utf-8")
        feedback = (SKILL / "references" / "feedback.md").read_text(encoding="utf-8")
        forms = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", examples, re.S)]
        owner = re.search(r"## The owner rules\n\n```bash\n(.*?)```", examples, re.S)[1]
        second = shlex.split(re.search(r"`(answer D5 [^`]*)`", examples)[1])
        comment = shlex.split(re.search(r"`(answer D4 [^`]*--ruling \"Approve[^`]*)`", feedback)[1]
                              .replace("<comment link>", "comment-3"))
        for layout in ("new", "version 7"):
            with self.subTest(layout=layout):
                self.use(layout)
                for number in range(1, 4):
                    self.submit(ask(f"Earlier question {number}?"))
                self.assertEqual(self.submit(forms[0]), "D4")
                self.decide("shown", "D4", "--where", "reply 1")
                for args in self.commands(owner, layout):
                    self.decide(*args)
                self.assertEqual(self.submit(ask("Should a price list get its own record?")), "D5")
                self.decide("shown", "D5", "--where", "reply 1")
                asked = self.submit(ask("Publish the latest Book version?"))
                self.decide("shown", asked, "--where", "reply 1")
                for ident, args in (("D5", second), (asked, ["answer", asked, *comment[2:]])):
                    if layout == "version 7":
                        args = args[:args.index("--choice")]
                    self.decide(*args)
                    if layout != "version 7":
                        self.decide("shown", ident, "--where", "reply 2")
                self.assertEqual(self.submit(forms[1]), "D7")
                self.decide("veto", "D7", "--ruling", "Allow several.")
                self.assertEqual({e["id"]: e["status"] for e in self.entries() if e["status"] != "open"},
                                 {"D4": "answered", "D5": "answered", asked: "answered", "D7": "vetoed"})
                self.assertNotIn("to confirm", self.decide("summary"))

    def test_printed_moves_keep_each_items_date_and_order(self):
        """Do what check prints for the old record, filling in only the fields it names."""
        for layout in LAYOUTS:
            with self.subTest(layout=layout):
                self.use(layout)
                self.moves_keep_dates()

    def moves_keep_dates(self):
        for line in self.check(BEFORE).stdout.splitlines():
            if ", run decisions.py " in line:
                self.follow(line)

        def title(question):  # a ruling taken on the direction form is named by the sentence of what holds
            return question.removeprefix("What holds for ").rstrip("?.")

        entries = self.entries()
        dated = {title(e["question"]): (e["added"][:10], (e["ruling"] or e["withdrawn"] or {}).get("at", "")[:10])
                 for e in entries}
        closed = {title(e["question"]): e["status"] for e in entries if e["status"] not in ("open", "standing")}
        self.assertEqual(closed, {"Do saved layouts survive a local reset": "answered", "Sign out": "answered",
                                  "Dragging the page": "answered", "Follow-up post to the architect": "withdrawn"})
        self.assertNotIn("to confirm", self.decide("summary"))
        self.assertEqual(dated["One source row to many entries"][0], "2026-11-05")
        self.assertEqual(dated["One active Book per Spine"][0], "2026-11-05")
        self.assertEqual(dated["Do saved layouts survive a local reset"], ("2026-11-05", "2026-11-05"))
        self.assertEqual(dated["Sign out"], ("2026-11-05", "2026-11-05"))
        self.assertEqual(dated["Follow-up post to the architect"], ("2026-11-01", "2026-11-01"))
        notes = self.ledger.with_suffix("")
        self.assertEqual(sorted(p.name for p in notes.glob("*.md")), ["D1.md", "D2.md", "D6.md"])  # they name sources
        page = self.page()
        self.assertRegex(panel(page, "research"), r"One source row to many entries\..*?Decided 2026-11-05")
        self.assertRegex(panel(page, "stopped"), r"2026-11-01</td>.*?Withdrawn: filled in")
        self.assertRegex(panel(page, "ruled"), r"2026-11-05</td>.*?Answered: ")

    def test_decision_items_anywhere_in_the_record_fail(self):
        for heading in ("### Decisions", "### Needs the owner", "### Answered by research (open to the owner's veto)",
                        "### Decisions already approved", "### Stopped"):
            with self.subTest(heading=heading):
                text = EXAMPLE.replace("### Lane work", f"{heading}\n\n- [ ] **Ship on Friday?**\n  - **Recommendation:** yes.\n\n### Lane work")
                done = self.check(self.record_file(text))
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("Ship on Friday?", done.stdout)
                self.assertIn("decisions.py new --template", done.stdout)

    DECISIONS_PARAGRAPH = EXAMPLE.split("### Decisions\n\n")[1].split("\n\n")[0] + "\n"
    LANE_ITEM = "- [x] **Lane 3:** ticket 60 delivered at `084daf3`, hosted CI green.\n"

    def test_decisions_section_holds_only_the_ledger_paragraph(self):
        for form in ["1. Ship the grid Friday?", "| Ship Friday? | open |", "> **D2. Ship Friday?** Recommendation: yes",
                     "Dana decided on 2026-12-14 to ship Friday.", "The release waits for the owner.",
                     "- Ship on Friday"]:
            with self.subTest(form=form):
                done = self.check(self.record_file(EXAMPLE.replace(
                    self.DECISIONS_PARAGRAPH, self.DECISIONS_PARAGRAPH + "\n" + form + "\n")))
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("holds only the paragraph naming the ledger", done.stdout)
        unnamed = EXAMPLE.replace(self.DECISIONS_PARAGRAPH, "The overview shows them.\n")
        self.assertIn("naming the decisions ledger", self.check(self.record_file(unnamed)).stdout)

    def test_a_decision_in_any_written_form_fails_elsewhere(self):
        for form in ["| Ship Friday? | open |", "> **D2. Ship Friday?** Recommendation: yes",
                     "#### Needs the owner\n\n1. Ship Friday?", "#### Should archived Books show?",
                     "- [ ] **Decision:** Should archived Books show? Recommendation: hide them.",
                     "  - **Recommendation:** hide them.", "1. Ruled 2026-12-14: hide archived Books."]:
            with self.subTest(form=form):
                done = self.check(self.record_file(EXAMPLE.replace(self.LANE_ITEM, self.LANE_ITEM + "\n" + form + "\n")))
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn(form.splitlines()[-1].strip("#|>-[] *1.").split("?")[0][:20].replace("**", ""),
                              done.stdout.replace("**", ""))

    def test_old_decision_headings_fail_at_any_level(self):
        for heading in ["## Needs Dana", "#### Answered by research", "##### Decisions already approved",
                        "#### Stopped"]:
            with self.subTest(heading=heading):
                done = self.check(self.record_file(EXAMPLE.replace(self.LANE_ITEM, self.LANE_ITEM + "\n" + heading + "\n")))
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn("delete this heading", done.stdout)

    def test_a_lane_that_refers_to_a_decision_by_id_passes(self):
        self.standard_ledger()
        text = EXAMPLE.replace(self.LANE_ITEM, self.LANE_ITEM + "- [ ] **Lane 4:** export held on D4.\n")
        text = text.replace("| Held | Write-back held on the ID question |", "| Held | Write-back held on D1 |")
        done = self.check(self.record_file(text))
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_stale_rule_for_answering_questions_is_named_with_its_new_wording(self):
        line = next(l for l in self.check(BEFORE).stdout.splitlines() if "the rule still sends decisions" in l)
        self.assertIn("as an ask in the decisions ledger", line)
        self.assertIn("in the ledger as choices open to <Owner>'s veto", line)
        old = EXAMPLE.replace("as an ask in the decisions ledger", "under **Needs the owner**")
        self.assertIn("the rule still sends decisions", self.check(self.record_file(old)).stdout)

    def test_a_ruling_row_in_done_fails(self):
        text = EXAMPLE.replace("| 2026-11-04 | Other |", "| 2026-11-04 | Ruling |")
        done = self.check(self.record_file(text))
        self.assertEqual(done.returncode, 1)
        self.assertIn("rulings are in the ledger", done.stdout)


class OpenAskFields(Scratch):
    """The page draws an open ask from the ledger's fields, as decisions.py card prints it, and names the notes
    file without printing it. check names an open ask recorded before cards had fields."""

    def in_a_repository(self):
        repo = self.tmp / "repo"
        (repo / ".git").mkdir(parents=True)
        self.ledger = repo / ".nthplusio-skills" / "decisions.json"
        self.ledger.parent.mkdir()
        self.begin(self.ledger)
        (self.ledger.parent / "config.json").write_text(json.dumps(
            {"schema_version": 1, "sections": {"decisions": {"publication": "file"}}}))

    def labels(self, ident):
        """The labels of an ask's card, in order, as the page draws them and as decisions.py card prints them."""
        drawn = [html.unescape(label) for label in re.findall(r"<dt>(.*?)</dt>", card_on_page(self.page(), ident))]
        printed = re.findall(r"\*\*([^*:]+):\*\*", self.decide("card", ident))
        return drawn, printed

    def test_open_ask_is_drawn_from_its_fields_with_lettered_options(self):
        self.in_a_repository()
        form = json.loads(json.dumps(ID_LINK))
        form.update(example="Document 14 keeps its Object link today.", blocks=["lane 2 write-back"])
        self.submit(form)
        drawn, printed = self.labels("D1")
        self.assertEqual(drawn, ["Recommendation", "Why it's asked", "Now", "Example", "Options", "Tradeoff",
                                 "Holding up"])
        self.assertEqual(drawn, printed)
        card = seen(card_on_page(self.page(), "D1"))
        for text in ["Recommendation (a) Keep the column pointing at the Object, and add a separate reference to the "
                     "source record. The document stays linked to the shared Object.",
                     "Why it's asked Lane 2 found the local column points at the Object",
                     "Now 2 of 32 documents are linked", "Example Document 14 keeps its Object link",
                     "Options (a) Keep the column pointing at the Object, and add a separate reference to the "
                     "source record. (b) Change the column to hold the source-record ID",
                     "Tradeoff One more column to fill on write.", "Holding up lane 2 write-back"]:
            with self.subTest(text=text):
                self.assertIn(text, card)

    def test_open_asks_are_drawn_in_the_ledgers_priority_order_with_its_priority_line(self):
        self.in_a_repository()
        self.submit(ask("Should the editor post a follow-up to the architect?"))
        self.submit({**ID_LINK, "blocks": ["lane 2 write-back"]})
        order = lambda: [ident for ident in re.findall(r'<details class="decision" id="decision-(D\d+)">', self.page())]
        queue = lambda: re.findall(r'class="card-link" data-target="decision-(D\d+)"', self.page())
        self.assertEqual(order(), ["D2", "D1"])
        self.assertIn("Priority 1 of 2. Holds up 1 thing.", seen(card_on_page(self.page(), "D2")))
        # D1's answer may change D2, so the ledger places D1 first, and the page follows it.
        self.decide("edit", "D2", "--after", "D1")
        self.assertEqual(order(), ["D1", "D2"])
        self.assertEqual(queue()[:2], ["D1", "D2"])
        drawn, printed = self.labels("D2")
        self.assertEqual(drawn, printed)
        self.assertEqual(drawn[-3:], ["Holding up", "Priority", "Answer first"])
        self.assertIn("Priority 1 of 2. D2 waits on this answer; holds nothing up.", seen(card_on_page(self.page(), "D1")))
        self.assertIn("Answer first D1", seen(card_on_page(self.page(), "D2")))

    def test_notes_file_is_named_and_never_printed(self):
        self.in_a_repository()
        self.submit({**ID_LINK, "blocks": ["lane 2 write-back"]})
        self.assertNotIn("decisions/D1.md", self.page())
        notes = Path(self.decide("notes", "D1"))
        notes.write_text(notes.read_text(encoding="utf-8") + "\nThe schema is at baseline/schema.sql:5010.\n",
                         encoding="utf-8")
        page = self.page()
        self.assertIn("Detail D1.md", seen(card_on_page(page, "D1")))
        self.assertNotIn(".nthplusio-skills/", page)
        self.assertIn("`.nthplusio-skills/decisions/D1.md`", self.decide("card", "D1"))
        for text in ("baseline/schema.sql:5010", "Ruled out", "What each answer sets in motion"):
            with self.subTest(text=text):
                self.assertNotIn(text, page)

    def test_notes_are_linked_once_the_ledger_says_where_they_are_published(self):
        self.in_a_repository()
        self.submit({**ID_LINK, "blocks": ["lane 2 write-back"]})
        self.submit(decided("Workers push branches.", "the editor", "It keeps each lane apart."))
        for ident in ("D1", "D2"):
            self.decide("notes", ident)
        self.decide("publish-notes", "docs/notes.md")  # a path opens nothing from a page hosted elsewhere
        page = self.page()
        self.assertIn("Detail D1.md", seen(card_on_page(page, "D1")))
        self.assertNotIn("docs/notes.md", page)
        self.decide("publish-notes", "https://example.test/notes?a=1&b=2")
        page = self.page()
        self.assertIn('<dd><a href="https://example.test/notes?a=1&amp;b=2">D1 notes</a></dd>', card_on_page(page, "D1"))
        self.assertIn('Detail: <a href="https://example.test/notes?a=1&amp;b=2">D2 notes</a>', page)
        self.assertNotIn("decisions/D1.md", page)
        self.decide("publish-notes", "https://example.test/decisions/{id}.md")  # one file per decision
        page = self.page()
        self.assertIn('<a href="https://example.test/decisions/D1.md">D1 notes</a>', page)
        self.assertIn('<a href="https://example.test/decisions/D2.md">D2 notes</a>', page)

    def test_the_ledgers_named_links_are_under_the_title(self):
        self.in_a_repository()
        self.submit(ID_LINK)
        self.assertNotIn("See also", self.page())
        self.decide("link", "Decisions 1 to 59, archive", "https://example.test/archive")
        self.decide("link", "A <local> file", "docs/old.md")  # only a web address is linked
        meta = re.search(r'<p class="meta">Last updated.*?</p>', self.page(), re.S).group()
        self.assertTrue(meta.endswith(
            ' See also: <a href="https://example.test/archive">Decisions 1 to 59, archive</a>.</p>'), meta)

    def test_a_ruling_row_gives_the_decision_whole(self):
        long = "Is " + " ".join(f"word{n}" for n in range(28)) + " kept?"  # 30 words, the most submit accepts
        self.assertGreater(len(long), 140)
        self.submit({**ID_LINK, "question": long})
        self.decide("shown", "D1", "--where", "reply 1")
        self.answer("D1", "Yes.", "--where", "owner message")
        row, = re.findall(r"<tr id=.*?</tr>", panel(self.page(), "ruled"), re.S)
        self.assertIn(f"D1 {long} Answered", seen(row))

    def test_an_action_only_the_owner_can_take_is_drawn_as_numbered_steps(self):
        self.submit({"template": "action", "question": "Will you rotate the deploy key?",
                     "why": "The key expires on Friday and only the owner can create one.",
                     "now": "Deploys work until Friday.",
                     "steps": ["Open the host's settings and create a key.", "Paste it into the DEPLOY_KEY secret."],
                     "if_wait": "Deploys stop on Friday.",
                     "recommended": {"because": "Rotate it today; it takes five minutes."}})
        drawn, printed = self.labels("D1")
        self.assertEqual(drawn, ["Recommendation", "Why it's asked", "Now", "What you do", "If you wait", "Holding up"])
        self.assertEqual(drawn, printed)
        card = card_on_page(self.page(), "D1")
        self.assertRegex(card, r"<ol><li>Open the host&#x27;s settings and create a key\.</li><li>Paste it")
        self.assertIn("If you wait Deploys stop on Friday. Holding up nothing yet", seen(card))

    def test_a_ruling_is_one_line(self):
        self.submit(ID_LINK)
        self.decide("shown", "D1", "--where", "thread 3")
        words = "Keep the Object link.\n\nAlso:\n- " + "\n- ".join(f"reader {n} moves to the new column" for n in range(1, 12))
        self.answer("D1", words, "--where", "owner message", "--at", "2026-11-05T10:00:00-06:00")
        ruled = panel(self.page(), "ruled")
        rows = re.findall(r"<tr id=.*?</tr>", ruled, re.S)
        self.assertEqual(len(rows), 1, rows)
        self.assertNotIn("\n", rows[0])
        row = seen(rows[0])
        self.assertRegex(row, r"^2026-11-05 D1 Which ID does a document's object link hold\? Answered: \u201cKeep the "
                              r"Object link\. Also: - reader 1 moves to the new column .*\u2026\u201d$")
        self.assertLessEqual(len(row.split("\u201c")[1]), 161)
        self.assertNotIn("reader 11", self.page())

    V1 = {"schemaVersion": 1, "published": None, "nextId": 4, "entries": [
        {"id": "D1", "kind": "ask", "question": "Ship on Friday?", "recommendation": "Ship Friday and backfill next week.",
         "options": ["(a) Backfill first.", "(b) Ship now and backfill next week."],
         "card": "**D1. Ship on Friday?**\n\n- **Evidence:** the dry run took 5 h 48 m.\n", "blocks": ["cut-release-branch"],
         "status": "open", "ruling": None, "withdrawn": None, "shown": None, "added": "2026-12-01T09:00:00+00:00"},
        {"id": "D2", "kind": "ask", "question": "Keep the old importer?", "recommendation": "No.", "options": [],
         "card": "**D2. Keep the old importer?**\n\n- **Evidence:** nothing calls it.\n", "blocks": [],
         "status": "answered", "ruling": {"text": "No, remove it.", "at": "2026-12-02T09:00:00+00:00", "where": None},
         "withdrawn": None, "shown": {"at": "2026-12-01T10:00:00+00:00", "where": "thread 3"},
         "added": "2026-12-01T09:00:00+00:00"},
        {"id": "D3", "kind": "decided", "question": "One active Book per Spine", "recommendation": "", "options": [],
         "card": "**One active Book per Spine (decided by me):** " + "a Spine shows one Book at a time for now. " * 6,
         "blocks": [], "status": "standing", "ruling": None, "withdrawn": None, "shown": None,
         "added": "2026-12-01T09:00:00+00:00"}]}

    def test_check_names_an_open_ask_recorded_before_cards_had_fields(self):
        self.ledger.write_text(json.dumps(self.V1), encoding="utf-8")
        done = self.check()
        self.assertEqual(done.returncode, 1, done.stdout)
        failed = [l for l in done.stdout.splitlines() if l.startswith("FAIL")]
        self.assertEqual(len(failed), 1, failed)  # the answered ask and the standing choice are not named
        self.assertRegex(failed[0], r'^FAIL D1 "Ship on Friday\?": .*recorded before cards had fields.*'
                                    r"decisions\.py new --from D1 > <form file>, fill why .*then decisions\.py edit D1 <form file>")
        card = seen(card_on_page(self.page(), "D1"))
        for text in ["D1. Ship on Friday?", "Recommendation Ship Friday and backfill next week.",
                     "Options (a) Backfill first. (b) Ship now and backfill next week.",
                     "Holding up cut-release-branch", "This card was recorded before cards had fields."]:
            with self.subTest(text=text):
                self.assertIn(text, card)
        self.assertNotIn("dry run", self.page())
        def give_fields(form):
            form.update(why="Finance asked for a tax region on every order.", now="Only new orders fill it.")
            form["options"][0]["recommended"] = {"because": "The release stays on date.",
                                                 "gives_up": "One week of incomplete reports."}

        self.revise("D1", give_fields)
        self.assertEqual(self.check().returncode, 0, self.check().stdout)
        page = self.page()
        self.assertNotIn("recorded before cards had fields", page)
        self.assertIn("Detail D1.md", seen(card_on_page(page, "D1")))
        self.assertNotIn(str(self.tmp), page)
        self.assertNotIn("dry run", page)  # the earlier card is in the notes file, which the page only names


class OwnerLosesNothing(Scratch):
    """The page gives the tiles, the queue with blocking work first, each decision's full detail, the choices
    open to veto, the rulings and the stopped work, all from the ledger."""

    def setUp(self):
        super().setUp()
        self.standard_ledger()
        self.html = self.page()

    def tile(self, key):
        return re.search(rf'<div class="n">(\d+)</div><div class="k"><button type="button" class="card-link" '
                         rf'data-target="{key}">', self.html).group(1)

    def test_tiles_count_the_ledger(self):
        self.assertEqual({k: self.tile(k) for k in ("needs", "ruled", "research", "stopped")},
                         {"needs": "2", "ruled": "2", "research": "1", "stopped": "1"})
        self.assertIn("1 holding up work", self.html)

    def test_queue_puts_the_blocking_ask_first(self):
        queue = re.search(r'<ol class="queue">.*?</ol>', self.html, re.S).group()
        self.assertLess(queue.index("Which ID does"), queue.index("Should bars change"))
        self.assertNotIn("Do saved layouts", queue)
        self.assertNotIn("One active Book", queue)

    def test_detail_shows_every_field_of_the_ask(self):
        needs = seen(panel(self.html, "needs"))
        first = ID_LINK["options"][0]["recommended"]
        for detail in [ID_LINK[name] for name in ("question", "why", "now")] + [*first.values()] + [
                "(a) Keep the column pointing at the Object", "(b) Change the column to hold the source-record ID",
                "Holding up lane 2 write-back", "Holding up nothing yet"]:
            with self.subTest(detail=detail):
                self.assertIn(detail, needs)

    def test_choices_open_to_veto_are_one_line_each(self):
        veto = panel(self.html, "research")
        self.assertEqual(len(re.findall(r"<li\b", veto)), 1, veto)
        self.assertIn("D3. One active Book per Spine. Decided by the editor. a Spine shows one Book at a time for now. "
                      "To undo: Allow more in the definition format.", seen(veto))
        self.assertNotIn("One source row", veto)

    def test_replaced_ruling_names_its_successor_in_both_views(self):
        self.decide("supersede", "D4", "--by", "D5")
        page = self.page()
        self.assertIn("Superseded by D5", panel(page, "ruled"))
        self.assertIn("D4 superseded by D5", panel(page, "history"))

    def test_rulings_keep_the_owners_words_and_their_history(self):
        ruled = panel(self.html, "ruled")
        rows = [seen(row) for row in re.findall(r"<tr id=.*?</tr>", ruled, re.S)]
        self.assertEqual(rows, [
            "2026-11-06 D5 One source row to many entries Vetoed: \u201cNo: a source row maps to exactly one entry.\u201d",
            "2026-11-05 D4 Do saved layouts survive a local reset? Answered: \u201cApproved as recommended. Layouts "
            "that matter go into the baseline.\u201d"])
        history = panel(self.html, "history")
        self.assertRegex(history, r"2026-11-05</td><td>Ruling</td>.*?Approved as recommended")
        self.assertRegex(history, r"2026-11-06</td><td>Ruling</td>.*?exactly one entry")
        self.assertIn('href="https://example.org/threads/T-orchestrator"', history)
        self.assertIn("Lane 3: ticket 60 live walk", history)
        self.assertNotIn("Approved as recommended", panel(self.html, "done"))

    def test_stopped_work_is_the_withdrawn_asks(self):
        rows = [seen(row) for row in re.findall(r"<tr id=.*?</tr>", panel(self.html, "stopped"), re.S)]
        self.assertEqual(rows, ["2026-11-02 D6 Should the editor post a follow-up to the architect? Withdrawn: "
                                "Already answered by the owner's drum ruling. No further posts."])

    def test_page_shows_the_summary_without_the_local_path(self):
        line = self.decide("summary")
        self.assertIn(html.escape(line.split(" Details: ")[0]), panel(self.html, "overview"))
        self.assertNotIn(str(self.tmp), self.html)

    def test_the_overview_gives_the_recommended_option_with_its_reason_or_why_there_is_none(self):
        unsure = {"template": "approval", "question": "Delete the staging copy?", "why": "It costs money every day.",
                  "now": "Nobody has read it since May.", "options": [{"text": "Delete it."}, {"text": "Hold."}],
                  "no_recommendation": "Only you know whether an audit needs it."}
        self.submit(unsure)
        overview = seen(panel(self.page(), "overview"))
        self.assertIn("Recommended: (a) Keep the column pointing at the Object, and add a separate reference to the "
                      "source record. The document stays linked to the shared Object.", overview)
        self.assertIn("No recommendation: Only you know whether an audit needs it.", overview)
        self.assertNotIn("Recommended: None.", overview)

    def test_bare_option_letter_is_spelled_out(self):
        key = "recommendation_as_written" if DECISIONS_MODULE.in_records(self.ledger) else "recommendation"
        self.rewrite("D2", lambda _, ask: ask.update({key: "(a)"}))  # an older ledger kept one such as this
        self.assertIn("Recommended: (a) Keep the column pointing at the Object", panel(self.page(), "overview"))

    def test_text_is_escaped_and_only_web_links_render(self):
        def script(form):
            form["question"] = "<script>alert(1)</script> [x](javascript:alert(1))?"
            form["options"][0]["recommended"]["because"] = "[x](javascript:alert(1)) <b>no</b>"

        self.revise("D1", script)
        page = self.page()
        self.assertNotIn("<script>alert", page)
        self.assertNotIn('href="javascript', page)
        self.assertIn("&lt;script&gt;", page)

    def test_deliveries_exclude_rulings_other_and_unclassified_history(self):
        text = EXAMPLE.split("## Done")[0] + """## Done

| Date | Kind | What | Where |
| --- | --- | --- | --- |
| 2026-11-09 | Delivery | Implemented the owner approval audit. Checks: 7. CI green | [code](https://example.org/commit/code) |
| 2026-11-08 | Other | Reviewed the rollback plan. CI failed | Planning |
| 2026-11-07 | | Legacy entry says delivered, but has no classification | [legacy](https://example.org/commit/legacy) |
"""
        page = self.page(self.record_file(text))
        delivered = panel(page, "done")
        self.assertIn("Implemented the owner approval audit", delivered)
        self.assertNotIn("Legacy entry says delivered", delivered)
        self.assertNotIn("Reviewed the rollback plan", delivered)
        self.assertIn("1 CI green, 0 failed", page)
        history = panel(page, "history")
        for entry in ("Implemented the owner approval audit", "Reviewed the rollback plan",
                      "Legacy entry says delivered", "Unclassified", "Approved as recommended"):
            self.assertIn(entry, history)

    def test_ci_badges_read_not_green_as_failed(self):
        rows = re.findall(r'<span class="ci (\w+)">', panel(self.html, "done"))
        self.assertEqual(rows, ["pass", "pass", "fail"])
        self.assertIn("2 CI green, 1 failed", self.html)

    def test_record_parts_stay_on_the_page(self):
        for detail in ["manual review. Comment on this record", 'href="https://example.org/threads/T-orchestrator"',
                       "identity rows built locally and uncommitted", 'href="https://example.org/runs/42017580376"']:
            with self.subTest(detail=detail):
                self.assertIn(detail, self.html)

    def test_parse_returns_the_record_and_its_decisions(self):
        done = run(SCRIPT, "parse", EXAMPLE_PATH, "--ledger", self.ledger, cwd=self.tmp)
        data = json.loads(done.stdout)
        self.assertEqual(data["title"], "layout-rebuild: work done and remaining")
        self.assertEqual([l["state"] for l in data["lanes"]], ["Idle", "Held", "Working"])
        self.assertEqual(data["decisions"]["summary"], self.decide("summary"))
        # In the ledger's priority order: the ask that holds something up comes before the older one that does not.
        self.assertEqual([a["blocks"] for a in data["decisions"]["open"]], [["lane 2 write-back"], []])
        self.assertEqual([(p["id"], p["rank"], p["of"], p["reason"]) for p in data["decisions"]["priority"]],
                         [("D2", 1, 2, "holds up 1 thing"), ("D1", 2, 2, "holds nothing up")])
        self.assertEqual(len(data["decisions"]["entries"]), 6)
        self.assertEqual(data["decisions"]["notes"], {})
        notes = self.decide("notes", "D2")
        data = json.loads(run(SCRIPT, "parse", EXAMPLE_PATH, "--ledger", self.ledger, cwd=self.tmp).stdout)
        self.assertEqual(data["decisions"]["notes"], {"D2": notes})
        self.assertEqual((data["decisions"]["notesPublished"], data["decisions"]["links"]), (None, []))


class SkillText(unittest.TestCase):
    """What the skill tells an editor that has only the skill."""

    TEXT = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    DOCUMENT = (SKILL / "references" / "document.md").read_text(encoding="utf-8")
    ANSWERING = (SKILL / "references" / "answering-questions.md").read_text(encoding="utf-8")

    def test_mapping_names_every_place_a_decision_sat(self):
        table = re.search(r"\| Where it sat .*?\n\n", self.DOCUMENT, re.S).group()
        for place, command in [("Needs the owner, open", "submit"), ("Holding up", "blocks"),
                               ("Decided by the editor", "--template decided"),
                               ("Answered by research", "--template decided"), ("Owner ruled", "answer"),
                               ("Decisions already approved", "answer"), ("Vetoed", "veto"),
                               ("Stopped", "withdraw")]:
            with self.subTest(place=place):
                row = next((r for r in table.splitlines() if r.startswith(f"| {place}")), "")
                self.assertIn(command, row, table)

    def test_routing_ladder_is_unchanged(self):
        for line in ["The editor decides reversible, in-scope questions itself",
                     "A research thread checks every other question",
                     "When the sources settle a question",
                     "Only a question the sources cannot settle goes to the owner"]:
            self.assertIn(line, " ".join(self.TEXT.split()))
        for step in ["**The editor can decide it:**", "**Otherwise, research it.**", "**The sources settle it:**",
                     "**The sources do not settle it:**"]:
            self.assertIn(step, self.ANSWERING)

    def test_reply_gives_the_summary_line_as_printed(self):
        text = " ".join(self.TEXT.split())
        self.assertRegex(text, r"summary`[^.]*exactly as printed")
        self.assertRegex(text, r"card again only when `decision-needed`")

    def test_run_tasks_are_blocked_as_root_slug_and_task(self):
        both = " ".join((self.TEXT + self.DOCUMENT).split())
        self.assertIn("`<rootSlug>/<task>`", both)
        self.assertRegex(both, r"plain names? for everything else")

    def test_text_gives_ledger_two_uses_and_names_no_other_home(self):
        files = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md")), *sorted((SKILL / "assets").glob("*.md"))]
        text = " ".join(" ".join(p.read_text(encoding="utf-8").split()) for p in files)
        for phrase in ("caller names another", "path the caller names", "or the path the caller", "unless the caller"):
            self.assertNotIn(phrase, text)
        self.assertIn("naming that file when a command runs from outside the repository", text)
        self.assertIn("a project in no Git repository", text)
        description = re.search(r"description: >-\n((?:  .*\n)+)", self.TEXT).group(1)
        self.assertNotRegex(description, r"with lanes,\s+owner decisions")
        self.assertIn("owner decision queue", " ".join(description.split()))

    def test_showing_a_card_again_is_decision_neededs_rule(self):
        for path in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]:
            text = " ".join(path.read_text(encoding="utf-8").split())
            with self.subTest(file=path.name):
                self.assertNotIn("cannot say where", text)
                found = re.findall(r"[^.]*\bshow\w* (?:a |the |its )?cards? again[^.]*\.", text)
                for sentence in found:
                    self.assertRegex(sentence, r"only when `decision-needed` says so\.$")
        self.assertIn("card again only when `decision-needed` says so.", " ".join(self.TEXT.split()))

    def test_an_ask_starts_from_the_bounded_lookups_and_never_the_whole_ledger(self):
        text = " ".join((SKILL / "references/decisions.md").read_text(encoding="utf-8").split())
        first = text.split("## Bring one question to the owner", 1)[1].split(" 2. ", 1)[0]
        self.assertIn("`summary`", first)
        self.assertIn("`find <words> --all`", first)
        self.assertNotIn("`list`", first)

    def test_every_flag_the_text_names_exists(self):
        help_text = {script.name: "".join(
            run(script, *sub, "--help", cwd=SKILL).stdout for sub in subs)
            for script, subs in [(SCRIPT, [["check"], ["overview"], ["parse"]]),
                                 (DECISIONS, [["new"], ["submit"], ["replace"], ["import"], ["answer"], ["veto"],
                                              ["withdraw"], ["edit"], ["shown"], ["summary"], ["list"], ["publish"], ["card"], ["notes"]])]}
        text = "\n".join(p.read_text(encoding="utf-8") for p in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))])
        for script, flag in set(re.findall(r"(record\.py|decisions\.py) [^`\n]*?(--[a-z-]+)", text)):
            with self.subTest(script=script, flag=flag):
                self.assertIn(flag, help_text[script])


class OneHomeVersion7(OneHome):
    LAYOUT = "version 7"


class OpenAskFieldsVersion7(OpenAskFields):
    LAYOUT = "version 7"


class OwnerLosesNothingVersion7(OwnerLosesNothing):
    LAYOUT = "version 7"


@unittest.skipUnless(os.environ.get("TRACKING_BROWSER_TEST") == "1" and shutil.which("agent-browser"),
                     "set TRACKING_BROWSER_TEST=1 with agent-browser installed")
class OverviewBrowser(Scratch):
    def setUp(self):
        super().setUp()
        self.standard_ledger()
        self.html_path = self.tmp / "overview.html"
        self.html_path.write_text(self.page(), encoding="utf-8")
        self.session = f"tracker-{self.tmp.name}"
        self.addCleanup(subprocess.run, ["agent-browser", "--session", self.session, "close"],
                        capture_output=True, timeout=60)
        self.browser("open", self.html_path.as_uri())
        self.browser("set", "viewport", "1100", "900", "2")

    def browser(self, *args):
        done = subprocess.run(["agent-browser", "--session", self.session, *args, "--json"],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr or done.stdout)
        response = json.loads(done.stdout)
        self.assertTrue(response["success"], response)
        return response["data"]

    def evaluate(self, code):
        return self.browser("eval", code)["result"]

    def selected(self, panel_id):
        self.browser("wait", "--fn", f"document.querySelector('#tab-{panel_id}').getAttribute('aria-selected') === 'true'")
        self.assertEqual(self.evaluate("[...document.querySelectorAll('[role=tabpanel]')].filter(p => !p.hidden).map(p => p.id)"), [panel_id])

    def test_tabs_stay_inside_sandboxed_srcdoc(self):
        host = self.html_path.with_name("host.html")
        host.write_text('<!doctype html><iframe id="tracker" sandbox="allow-scripts" '
                        'style="width:100%;height:800px" srcdoc="'
                        + html.escape(self.html_path.read_text(), quote=True) + '"></iframe>', encoding="utf-8")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(host.parent)))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, daemon=True).start()
        self.browser("open", f"http://127.0.0.1:{server.server_port}/host.html")
        self.evaluate("window.frameLoads = 0; document.querySelector('#tracker').addEventListener('load', () => window.frameLoads++)")

        def activate(role, name):
            snapshot = self.browser("snapshot", "-i")
            ref = next(ref for ref, value in snapshot["refs"].items()
                       if value["role"] == role and value["name"] == name)
            self.browser("click", "@" + ref)
            return self.browser("snapshot", "-i")

        for name in ("Needs the owner", "Owner ruled", "Open to veto", "Lanes", "Delivered", "Stopped"):
            activate("tab", "Overview")
            snapshot = activate("button", name)
            self.assertIn(f'tab "{name}" [selected', snapshot["snapshot"])
        activate("tab", "Overview")
        activate("button", "D2. Which ID does a document's object link hold?")
        self.assertIn("One more column to fill on write", self.browser("snapshot")["snapshot"])
        self.assertEqual(self.evaluate("window.frameLoads"), 0, "A tracker control navigated the frame away")

    def test_tiles_decisions_lanes_and_keyboard(self):
        self.selected("overview")
        for panel_id, expected in [("needs", "Which ID does"), ("ruled", "Approved as recommended"),
                                   ("research", "One active Book per Spine"), ("lanes", "identity rows built locally"),
                                   ("done", "Checks: check 476"), ("stopped", "No further posts")]:
            with self.subTest(panel=panel_id):
                self.browser("click", f'.tile button[data-target="{panel_id}"]')
                self.selected(panel_id)
                self.assertIn(expected, self.evaluate(f"document.querySelector('#{panel_id}').innerText"))
                self.browser("click", "#tab-overview")
                self.selected("overview")
        self.browser("click", ".queue li:first-child button")
        self.selected("needs")
        self.assertTrue(self.evaluate("document.querySelector('.decision').open"))
        self.assertIn("2 of 32 documents are linked", self.evaluate("document.querySelector('.decision[open] dl').innerText"))
        self.assertEqual(self.evaluate("location.hash"), "")
        self.browser("focus", "#tab-lanes")
        self.browser("press", "ArrowRight")
        self.selected("done")
        for width in (390, 1100):
            self.browser("set", "viewport", str(width), "900", "2")
            for panel_id in ("overview", "needs", "ruled", "research", "history", "stopped"):
                self.browser("click", f"#tab-{panel_id}")
                self.selected(panel_id)
                self.assertTrue(self.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, panel_id))
        self.assertEqual(self.browser("errors")["errors"], [])


if __name__ == "__main__":
    unittest.main()
