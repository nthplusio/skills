"""Separate recorder processes share only the durable records and the host's observations."""

from datetime import datetime, timedelta, timezone
import json
import shutil
import subprocess
import sys

import test_acceptance as goals
import test_continuation as checkpoint
import test_preflight as preflight
import decisions  # test_preflight puts scripts/ on the path
from test_run import (SCRIPT, ago, asked, choices, decided, imported, keep_version_7, ledger_bytes, review_flags,
                      revised, task)


class Cards(goals.GoalRuns):
    decide = checkpoint.Checkpoint.decide

    def setUp(self):
        super().setUp()
        self.ledger = self.root / ".nthplusio-skills/decisions.json"

    def write(self, command, *args, reject=False):
        return (self.refused if reject else self.ok)(command, *args, *self.writer())

    def claim(self, key, *args):
        return self.write("claim-card", "--decision", key, *args)["receipt"][0]

    def reconcile(self, item, receipt, reject=False):
        return self.write("reconcile-card", "--claim", item["id"], "--receipt", receipt, reject=reject)

    def reply(self, item, source, text, *, reject=False, conversation="lead", kind="ruling"):
        self.original(source, kind, text, conversation=conversation, decision=item["decision"], card=item["card"],
                      at=ago(0), purpose="design")
        return self.write("reply-card", "--source-ref", source, "--principal", "owner", "--conversation", conversation,
                          "--text", text, reject=reject)

    def test_inspect_reuses_a_fresh_listing_without_advancing_the_clock_or_review(self):
        self.begin("one")
        self.enter()
        self.observe()
        self.ok("review-decisions", "--impact", "Compare dates", "--area", "R1", "research", "dates")
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-dates", "--brief", brief, "--route", "transfer", "--collect", "report")
        seen = self.ok("reconcile")["inspections"]["dates"]
        before = self.ok("next")["token"]
        inspect = ("inspect", "--task", "dates", "--state", "working")
        self.assertEqual(self.ok(*inspect)["inspected"], seen["at"])
        view = self.ok("next")
        self.assertEqual(view["token"], before)
        self.assertFalse(view["decisionQueue"]["reviewRequired"])
        self.assertFalse(view["toInspect"])
        expired = datetime.fromisoformat(seen["at"]) + timedelta(minutes=15, milliseconds=1)
        _, stale, _ = preflight.Preflight.command(self, expired, "next", self.workspace)
        self.assertIsNone(stale["lifecycle"]["inspections"]["dates"])
        self.assertIn("dates", stale["obligations"]["workerChecks"])
        self.ok("reconcile", "--entry", "--writer", "lead")
        self.assertIsNone(self.ok("reconcile")["inspections"]["dates"])
        self.assertIn("dates", self.ok("next")["obligations"]["workerChecks"])
        listing = self.root / "delivery.json"
        self.assertIn("predates", self.write("observe", "--source", "host", "--file", listing, reject=True))
        listing.write_text(json.dumps([{**goals.WORKER, "handle": "T-dates", "state": "working", "archived": False}]))
        self.write("observe", "--source", "host", "--file", listing)
        self.assertTrue(self.ok(*inspect)["unchanged"])
        self.ok(*inspect, "--note", "Checking the second source")
        self.assertEqual(self.row("dates")["inspected"]["note"], "Checking the second source")
        self.ok("inspect", "--task", "dates", "--state", "blocked", "--note", "Missing date")
        self.assertEqual(self.ok("reconcile")["inspections"]["dates"]["state"], "blocked")

    def test_claim_survives_restore_and_only_inspected_absence_permits_transfer(self):
        mandate = {"role": "planner", "scope": "calendar", "seat": "judgment", "contribution": "research",
                   "discussion": "calendar options", "independence": "do not approve own work", "end": "date agreed"}
        self.decide(*asked("Which calendar?", ("Use the solar calendar", "Use the lunar calendar")))
        goal = self.start(self.research, self.review, mandates=[mandate], decisionIds=["D1"])["goal"]
        self.enter()
        self.write("assign-role", "--role", "planner", "--handle-id", "specialist", "--next-action", "Check dates")
        self.ok("review-decisions", "--impact", "The calendar determines how to compare dates",
                "--area", "R1", "settled", "The report requires sources")
        host = self.original("hi", "status", "Show me the dates", conversation="specialist")
        self.assertIn("verifiable", self.write("claim-card", "--decision", "D1", "--role", "planner", reject=True))
        host["destinations"] = [{"owner": "owner", "goal": goal, "conversation": "specialist", "canVerify": True}]
        self.host_file.write_text(json.dumps(host))
        claim = self.claim("D1", "--role", "planner")
        self.assertEqual(claim["destination"], "specialist")
        self.assertIn("no receipt", decisions.load(self.ledger)["entries"][0]["shown"]["where"])
        self.assertFalse(self.ok("next")["decisionQueue"]["presentedAt"])
        shutil.rmtree(self.workspace.parent)
        subprocess.run([sys.executable, "-B", SCRIPT, "restore", "--handle", "lead"], env=self.env,
                       check=True, capture_output=True)
        self.enter()
        view = self.ok("next")
        self.assertEqual(view["decisionQueue"]["reconcileCards"], [claim])
        self.assertIsNone(view["decisionQueue"]["askNext"])
        self.assertTrue(any(a["subject"] == claim["id"] for a in view["actions"]))
        self.write("claim-card", "--decision", "D1", reject=True)
        self.reconcile(claim, "missing", reject=True)
        self.reconcile(claim, self.delivery(claim, "absent"), reject=True)
        self.reconcile(claim, self.delivery(claim, "absent", complete=True))
        lead = self.claim("D1")
        self.assertNotEqual(claim["id"], lead["id"])
        self.assertEqual(lead["destination"], "lead")
        self.reconcile(lead, self.delivery(lead, to="specialist"), reject=True)
        receipt = self.delivery(lead)
        self.reconcile(lead, receipt)
        shown = ledger_bytes(self.ledger)
        self.assertTrue(self.reconcile(lead, receipt)["unchanged"])
        self.assertEqual(ledger_bytes(self.ledger), shown)
        self.write("claim-card", "--decision", "D1", "--role", "planner", reject=True)
        self.reply(lead, "choice", "Use the solar calendar", conversation="specialist")
        self.assertEqual(decisions.load(self.ledger)["entries"][0]["ruling"]["text"], "Use the solar calendar")

    def test_a_reworded_criterion_lists_finished_work_once_and_stays_unproven_until_checked(self):
        def plan(criterion):
            others = [{**self.research, "name": n, "seatReason": f"The {n} disagree"} for n in ("notes", "index")]
            self.plan(self.research, *others, {**self.review, "dependsOn": ["dates", "notes"]}, rootSlug="one", repoUrl=None,
                      baseBranch=None, acceptanceCriteria=[criterion],
                      outcomes=[{"outcome": "Dates", "criteria": ["R1"], "tasks": ["dates", "notes", "index"]}])

        self.use("one")
        plan("Do not invent a date")
        self.ok("init")
        self.enter()
        self.observe()
        finding = self.attempt("dates")
        self.attempt("notes")
        self.attempt("review")
        self.check("--result-file", finding)
        self.decide(*asked("Reword R1?", blocks=["one/notes"]))
        self.ok("review-decisions", "--impact", "Compared the dates", "--area", "R1", "settled", "The sources fix the date")
        self.decide("shown", "D1", "--where", "reply 1")
        self.decide("answer", "D1", "--source", "owner", "--where", "message", "--ruling", "Reword it")
        self.link_answer("D1", criterion="R1")
        self.quality("amend", "--decision", "D1", "--criterion", "R1", "--text", "Never invent a date").check_returncode()
        plan("Never invent a date")
        self.ok("sync", seen=False)
        queue = self.ok("next")["decisionQueue"]
        changes = {c["id"]: c for c in queue["changes"]}
        self.assertEqual(changes["amendment:A1"]["finished"], ["Q1", "task:dates", "task:notes", "task:review"])
        self.assertIn("task:index", changes["amendment:A1"]["affected"])
        # The ruling also names notes directly, so notes and what depends on it still need their own reasons.
        self.assertEqual(changes["D1"]["finished"], ["task:dates"])
        self.assertLessEqual({"task:index", "task:notes", "task:review"}, set(queue["reconsider"]))
        self.assertNotIn("task:dates", queue["reconsider"])
        self.ok("review-decisions", "--impact", "Same dates, firmer wording", "--area", "R1", "settled", "The sources fix the date")
        out = self.ok("next")
        self.assertFalse(out["decisionQueue"]["reviewRequired"])
        self.assertIn("changed after the check", out["quality"]["gaps"]["R1"])
        self.observe()
        self.attempt("review")
        self.check("--result-file", finding)
        self.assertEqual(self.ok("next")["quality"]["gaps"], {})

    def sibling_cards(self, names=("one", "two")):
        goal = self.begin(names[0])["goal"]
        for name in names[1:]:
            self.begin(name, goal)
        for name in names:
            self.decide(*asked(f"Calendar for {name}?", ("Use UTC", "Use local time"), blocks=[f"{name}/dates"]))
        for name in reversed(names):
            self.use(name)
            self.ok("review-decisions", "--impact", "Confirm dates in order", "--area", "R1", "research", "dates")

    def assert_second_claimable_after_restart(self):
        self.enter()
        self.observe()
        self.write("claim-card", "--decision", "D1", reject=True)
        self.use("two")
        self.observe()
        view = self.ok("next")
        self.assertEqual(view["decisionQueue"]["activeQuestions"], [])
        self.assertEqual(view["decisionQueue"]["askNext"], "D2")
        self.assertEqual([(a["run"], a["subject"]) for a in view["actions"] if a["type"] == "present"], [("two", "D2")])
        verdict = self.verdict()
        self.assertEqual((verdict["verdict"], verdict["canEndTurn"]), ("continue", False))
        second = self.claim("D2")
        self.reconcile(second, self.delivery(second))
        self.write("claim-card", "--decision", "D2", reject=True)
        self.assertEqual(self.ok("next")["decisionQueue"]["presentedAt"], {"D2": "reply 3"})

    def test_absent_claim_keeps_its_place_only_until_its_member_withdraws(self):
        self.sibling_cards()
        first = self.claim("D1")
        self.reconcile(first, self.delivery(first, "absent", complete=True))
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D1")
        self.use("two")
        self.write("claim-card", "--decision", "D2", reject=True)
        self.use("one")
        self.withdraw(self.ok)
        self.assert_second_claimable_after_restart()

    def test_withdrawn_claim_blocks_until_absence_is_confirmed(self):
        self.sibling_cards()
        first = self.claim("D1")
        self.withdraw(self.ok)
        self.enter()
        self.reconcile(first, self.delivery(first, "absent", complete=False), reject=True)
        self.use("two")
        view = self.ok("next")
        self.assertEqual(view["decisionQueue"]["activeQuestions"], ["D1"])
        self.assertIn(first["id"], [a["subject"] for a in view["actions"] if a["type"] == "reconcile"])
        self.write("claim-card", "--decision", "D2", reject=True)
        self.use("one")
        self.reconcile(first, self.delivery(first, "absent", complete=True))
        self.assert_second_claimable_after_restart()

    def test_withdrawn_delivery_needs_a_current_owner_deferral(self):
        self.sibling_cards()
        first = self.claim("D1")
        self.withdraw(self.ok)
        self.reconcile(first, self.delivery(first))
        self.enter()
        self.use("two")
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual(queue["activeQuestions"], ["D1"])
        self.assertEqual(queue["presentedAt"], {"D1": "reply 3"})
        self.write("claim-card", "--decision", "D2", reject=True)
        self.use("one")
        self.reply(first, "later", "Ask later", kind="defer")
        self.use("two")
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D2")
        writer = self.writer()
        original = self.host_file.read_bytes()
        self.original("later", "defer", "Wait for my answer", revision="v2", decision="D1", card=first["card"])
        self.refused("claim-card", "--decision", "D2", *writer)
        self.assertEqual(self.ok("next")["decisionQueue"]["activeQuestions"], ["D1"])
        self.host_file.write_bytes(original)
        self.assertEqual(self.claim("D2")["decision"], "D2")

    def test_paused_first_card_yields_to_a_ready_sibling_until_release(self):
        self.sibling_cards(("one", "two", "three"))
        self.assertEqual([a["subject"] for a in self.ok("next")["actions"] if a["type"] == "present"], ["D1"])
        first = self.claim("D1")
        self.reconcile(first, self.delivery(first, "absent", complete=True))
        self.original("hold", "pause", "Hold one", scope="one", release="Owner releases one")
        self.write("record", "--kind", "pause", "--principal", "owner", "--source-ref", "hold",
                   "--scope", "one", "--text", "Hold one")
        self.assert_second_claimable_after_restart()
        self.use("one")
        self.original("go", "resume", "Go", scope="one", pauseRef="hold")
        self.write("record", "--kind", "resume", "--principal", "owner", "--source-ref", "go",
                   "--scope", "one", "--text", "Go", "--pause-ref", "hold")
        self.assertEqual(self.ok("next")["decisionQueue"]["presentedAt"], {"D2": "reply 3"})
        self.write("claim-card", "--decision", "D1", reject=True)
        self.use("two")
        self.original("later", "defer", "Ask later", scope="two", decision="D2", at=ago(0),
                      card=self.ok("next")["decisionQueue"]["cardDigests"]["D2"])
        self.write("reply-card", "--source-ref", "later", "--principal", "owner", "--text", "Ask later")
        self.use("one")
        self.assertEqual(self.claim("D1")["decision"], "D1")

    def test_one_active_card_across_siblings_until_the_owner_requests_parallel_discussion(self):
        self.sibling_cards()
        sibling = self.workspace.parent / "two" / "plan.json"
        original = sibling.read_bytes()
        writer = self.writer()
        sibling.write_text(json.dumps({**json.loads(original), "goal": "Change the reporting period"}))
        self.assertIn("unclaimed", self.refused("claim-card", "--decision", "D1", *writer))
        sibling.write_bytes(original)
        first = self.claim("D1")
        self.use("two")
        self.assertIsNone(self.ok("next")["decisionQueue"]["askNext"])
        self.use("one")
        self.reconcile(first, self.delivery(first))
        self.use("two")
        self.assertEqual(self.ok("next")["decisionQueue"]["presentedAt"], {"D1": "reply 3"})
        self.write("claim-card", "--decision", "D2", reject=True)
        self.original("both", "parallel", "Ask both now", enabled=True)
        self.write("reply-card", "--source-ref", "both", "--principal", "owner", "--text", "Ask both now")
        writer = self.writer()
        original = self.host_file.read_bytes()
        self.original("both", "parallel", "Ask one at a time", revision="v2", enabled=False)
        self.refused("claim-card", "--decision", "D2", *writer)
        self.assertFalse(self.ok("next")["decisionQueue"]["parallel"])
        self.host_file.write_bytes(original)
        self.assertEqual(self.claim("D2")["decision"], "D2")

    def test_old_receipt_does_not_show_revised_options_or_authorize_a_late_reply(self):
        self.decide(*asked("What is the date?"))
        self.start(self.research, self.review, decisionIds=["D1"])
        self.ok("review-decisions", "--impact", "Question needs the owner", "--area", "R1", "research", "dates")
        old = self.claim("D1")
        revised(self.decide, "replace", "D1",
                options=choices(("Publish today", "Publish next month"), "Readers are waiting."))
        self.reconcile(old, self.delivery(old))
        self.assertIsNone(decisions.load(self.ledger)["entries"][1]["shown"])
        self.ok("review-decisions", "--impact", "Publish dates now differ")
        current = self.claim("D2")
        self.assertNotEqual(old["card"], current["card"])
        self.reconcile(current, self.delivery(current, where="reply 4"))
        self.assertIn("D2", self.reply(old, "late", "Option B", reject=True))
        self.assertEqual(self.ok("next")["decisionQueue"]["open"], ["D2"])
        self.reply(current, "confirmed", "Publish next month")
        self.assertFalse(self.ok("next")["decisionQueue"]["open"])

    def answer_dates(self):
        self.sibling_cards(("one",))
        card = self.claim("D1")
        self.reconcile(card, self.delivery(card))
        self.reply(card, "choice", "Use UTC")
        self.decide("consequence", "D1", "--kind", "none", "--what", "Both sources already use UTC")
        self.ok("review-decisions", "--impact", "Compare dates in UTC", "--area", "R1", "research", "dates")
        return card

    def test_adapter_cannot_supply_an_unnamed_answer(self):
        self.sibling_cards(("one",))
        card = self.claim("D1")
        self.reconcile(card, self.delivery(card))
        before = ledger_bytes(self.ledger)
        self.assertIn("one ready-made reply", self.reply(card, "choice", "All recommended", reject=True))
        self.assertFalse(self.ok("next")["decisionQueue"]["pendingReplies"])
        self.assertEqual(before, ledger_bytes(self.ledger))
        self.reply(card, "named", "D1a")

    def test_a_reply_that_picks_no_option_is_recorded_and_waits_to_be_confirmed(self):
        self.sibling_cards(("one",))
        card = self.claim("D1")
        self.reconcile(card, self.delivery(card))
        words = "Keep whatever the reports already use."
        self.reply(card, "choice", words)
        record = json.loads(self.ledger.with_suffix("").joinpath("D1.json").read_text())
        self.assertEqual((record["ruling"]["words"], record["ruling"].get("choice"), record["reading"]["shown"]),
                         (words, None, None))

    def test_edited_blocking_answer_reopens_run_evidence_without_an_explicit_decision(self):
        card = self.answer_dates()
        first = self.accept()
        self.begin("two", first["goalId"])
        self.accept()
        self.use("one")
        self.observe()
        self.assertTrue(self.wide()["accepted"])
        original = self.host_file.read_bytes()
        self.original("choice", "ruling", "Use local time", revision="v2", decision="D1", card=card["card"], purpose="design")
        self.enter()
        self.observe()
        self.use("two")
        self.observe()
        view = self.ok("next")
        self.assertTrue(view["goalAccepted"])
        self.assertFalse(view["goalWide"]["accepted"])
        self.use("one")
        view = self.ok("next")
        self.assertIn("D1", view["quality"]["gaps"]["R1"])
        self.assertFalse(view["goalAccepted"])
        self.assertNotEqual(self.verdict()["verdict"], "complete")
        self.deliver(self.refused)
        self.host_file.write_bytes(original)
        self.assertTrue(self.wide()["accepted"])

    def test_a_fresh_verifier_cannot_replace_a_changed_owner_answer(self):
        card = self.answer_dates()
        self.accept()
        original = self.host_file.read_bytes()
        self.original("choice", "ruling", "Use local time", revision="v2", decision="D1", card=card["card"], purpose="design")
        result = self.root / "one-dates-handoff.md"
        result.write_text(result.read_text() + "\nSources agree.\n")
        self.attempt("review")
        check = ("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "pass",
                 "--method", "compare sources", "--expected", "no date", "--observed", "none invented", "--result-file", result)
        refused = self.quality(*check)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("D1", refused.stderr)
        self.assertFalse(self.wide()["accepted"])
        self.host_file.write_bytes(original)
        self.assertFalse(self.wide()["accepted"])
        self.quality(*check).check_returncode()
        self.assertTrue(self.wide()["accepted"])

    def test_omitting_a_disputed_citation_cannot_restore_delivery(self):
        self.begin("one")
        self.decide(*imported("Which time zone?", "Use UTC", where="choice", at=ago(60)))
        self.link_answer("D1", purpose="design")
        self.decide("consequence", "D1", "--kind", "none", "--what", "Both sources already use UTC")
        result = self.root / "one-dates-handoff.md"
        self.accept("--result-file", result, "--decision", "D1")
        self.assertTrue(self.wide()["accepted"])
        original = self.host_file.read_bytes()
        self.original("choice", "ruling", "Use local time", revision="v2", purpose="design")
        self.enter()
        self.observe()
        self.assertIn("D1", self.ok("next")["quality"]["gaps"]["R1"])
        for fresh in (False, True):
            if fresh:
                result.write_text(result.read_text() + "\nSources agree.\n")
                self.attempt("review")
            refused = self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "pass",
                                   "--method", "compare sources", "--expected", "no date", "--observed", "none invented",
                                   "--result-file", result)
            self.assertEqual(refused.returncode, 1, refused.stdout)
            self.assertIn("D1", refused.stderr)
            self.assertFalse(self.wide()["accepted"])
            self.deliver(self.refused)
        self.host_file.write_bytes(original)
        self.check("--result-file", result)
        self.assertTrue(self.wide()["accepted"])
        self.deliver(self.ok)

    def test_editing_the_veto_that_replaced_a_blocking_answer_prevents_delivery(self):
        self.use("one")
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=["D2"])
        self.decide(*asked("Which time zone?", ("Use UTC", "Use local time"), blocks=["one/dates"]))
        self.decide(*decided("Use UTC.", "Dates agree."))
        self.ok("init")
        for key, source, text, kind in (("D1", "choice", "Use UTC", "ruling"),
                                        ("D2", "objection", "Use local time", "veto")):
            self.ok("review-decisions", "--impact", "Discuss date choices", "--area", "R1", "research", "dates")
            card = self.claim(key)
            self.reconcile(card, self.delivery(card))
            self.reply(card, source, text, kind=kind)
            self.decide("consequence", key, "--kind", "none", "--what", "Both sources agree")
        self.decide("supersede", "D1", "--by", "D2")
        # The disclosure is over. Only D1's task block now points to the veto.
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.ok("review-decisions", "--impact", "Use local time instead", "--area", "R1", "research", "dates")
        self.assertTrue(self.accept()["goalAccepted"])
        original = self.host_file.read_bytes()
        self.original("objection", "veto", "Use UTC", decision="D2", card=card["card"], revision="v2", purpose="design")
        self.enter()
        self.observe()
        view = self.ok("next")
        self.assertFalse(view["goalWide"]["accepted"])
        self.assertIn("D2", view["quality"]["gaps"]["R1"])
        self.deliver(self.refused)
        self.host_file.write_bytes(original)
        self.assertTrue(self.wide()["accepted"])
        self.deliver(self.ok)

    def test_only_the_affected_criterion_needs_rechecking_after_a_replacement(self):
        self.use("one")
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date", "List both sources"])
        self.ok("init")
        self.enter()
        self.observe()
        self.decide(*imported("Which zone?", "Use UTC", where="choice", at=ago(60)))
        self.link_answer("D1", purpose="design")
        self.decide("consequence", "D1", "--kind", "none", "--what", "Both sources agree")
        result = self.attempt("dates")
        self.attempt("review")
        self.check("--result-file", result, "--decision", "D1")
        self.quality("check", "--criterion", "R1", "R2", "--result-file", result, "--reviewer", self.handles()[-1],
                     "--outcome", "pass", "--method", "compare sources", "--expected", "two sources",
                     "--observed", "both listed").check_returncode()
        review = ("review-decisions", "--impact", "Dates accounted for", "--area", "R1", "settled", "Confirmed the zone",
                  "--area", "R2", "settled", "Listed both sources")
        self.ok(*review)
        self.assertTrue(self.wide()["accepted"])
        self.original("choice", "ruling", "Use local time", revision="v2", purpose="design")
        self.assertEqual(list(self.ok("next")["quality"]["gaps"]), ["R1"])
        self.decide(*imported("Which zone?", "Use local time", where="changed", at=ago(1)))
        self.decide("consequence", "D2", "--kind", "none", "--what", "Both sources agree")
        self.decide("supersede", "D1", "--by", "D2")
        self.link_answer("D2", purpose="design")
        self.ok(*review)
        self.assertEqual(list(self.ok("next")["quality"]["gaps"]), ["R1"])
        self.deliver(self.refused)
        self.check("--result-file", result)
        self.deliver(self.ok)

    def test_edited_original_reopens_the_check_that_cited_the_card(self):
        card = self.answer_dates()
        self.accept("--result-file", self.root / "one-dates-handoff.md", "--decision", "D1")
        self.close()
        self.assertTrue(self.wide()["accepted"])
        original = self.host_file.read_bytes()
        self.original("choice", "ruling", "Use local time", revision="v2", decision="D1", card=card["card"], purpose="design")
        self.enter()
        self.observe()
        view = self.ok("next")
        self.assertFalse(view["goalWide"]["accepted"])
        self.assertIn("D1", view["quality"]["gaps"]["R1"])
        self.assertNotEqual(self.verdict()["verdict"], "complete")
        self.deliver(self.refused)
        self.host_file.write_bytes(original)
        self.assertTrue(self.wide()["accepted"])
        self.deliver(self.ok)

    def test_manual_ledger_writes_cannot_bypass_an_unreconciled_claim(self):
        keep_version_7(self.ledger)  # an older decisions.py wrote it
        self.decide(*asked("What is the date?"))
        self.start(self.research, self.review, decisionIds=["D1"])
        self.ok("review-decisions", "--impact", "Confirm the deadline", "--area", "R1", "research", "dates")
        claim = self.claim("D1")
        receipt = self.delivery(claim)
        at = json.loads(self.host_file.read_text())["deliveries"][-1]["at"]
        saved = json.loads(self.ledger.read_bytes())  # an older copy of decisions.py marks a claimed card by hand
        saved["entries"][0]["shown"] = {"at": at, "where": "reply 3"}
        self.ledger.write_text(json.dumps(saved))
        self.decide("answer", "D1", "--source", "owner", "--where", "deadline", "--at", at, "--ruling", "Today")
        self.original("deadline", "ruling", "Today", decision="D1", card=claim["card"], at=at, purpose="design")
        link = ("link-ruling", "--decision", "D1", "--purpose", "design", "--source-ref", "deadline", "--principal", "owner")
        self.assertIn("reconcile-card", self.write(*link, reject=True))
        self.reconcile(claim, receipt)
        self.write(*link)


class Reviews(checkpoint.Checkpoint):
    def test_interrupted_shown_and_answer_reconcile_by_source_without_another_ledger_write(self):
        self.env.pop("ORCHESTRATE_STORE", None)
        self.start(task("report"))
        self.decide(*asked("Which branch?", ("Use main", "Use a release branch"), blocks=["demo/report"]))
        self.ok("review-decisions", "--impact", "Confirm the publication branch")
        claim = self.ok("claim-card", "--decision", "D1", "--writer", "lead",
                        "--seen", self.ok("next")["token"])["receipt"][0]

        def interrupt(command, args, step, field):
            # With no store: journal, backup and replace each private record, clear journal, then the ledger write.
            token = self.ok("next")["token"]
            self.env["ORCHESTRATE_CRASH_AT"] = str(step)
            result = self.run_cli(command, *args, "--writer", "lead", "--seen", token)
            self.env.pop("ORCHESTRATE_CRASH_AT")
            self.assertEqual(result.returncode, 75, result.stderr)
            ledger = ledger_bytes(self.ledger)
            self.assertIsNotNone(decisions.load(self.ledger)["entries"][0][field])
            self.assertTrue(any(item[0] == "reconcile" for item in self.resumed_items()))
            self.assertIsNone(self.ok("next")["decisionQueue"]["askNext"])
            self.ok(command, *args, "--writer", "lead", "--seen", self.ok("next")["token"])
            self.assertEqual(ledger_bytes(self.ledger), ledger)
            self.assertFalse(any(item[0] == "reconcile" for item in self.resumed_items()))

        interrupt("reconcile-card", ("--claim", claim["id"], "--receipt", self.delivery(claim)), 5, "shown")
        self.original("confirmed", "ruling", "Use main", decision="D1", card=claim["card"], purpose="design", at=ago(0))
        interrupt("reply-card", ("--source-ref", "confirmed", "--principal", "owner", "--text", "Use main"), 7, "ruling")
        self.ok("review-decisions", "--impact", "Main confirmed by owner")
        self.assertEqual(self.ok("next")["launchable"], ["report"])

    def test_changed_inputs_and_every_affected_descendant_need_a_current_disposition(self):
        self.decide(*asked("Which audience?", blocks=["demo/report"]))
        self.decide(*asked("Which deadline?"))
        tasks = [task("report"), task("check", "verifier", dependsOn=["report"]), task("other")]
        plan = dict(decisionIds=["D1", "D2"], decisionAreas=["Audience", "Deadline", "Translation", "Dates"])
        self.start(*tasks, **plan, decisionRoutes=[{"topic": "Translation", "after": ["D1"]}])
        review = ("review-decisions", "--impact", "Translation depends on audience")
        audience = ("--area", "A1", "decision", "D1")
        areas = (*audience, "--area", "A2", "decision", "D2", "--area", "A3", "conditional", "Translation",
                 "--area", "A4", "fact", "archive: dates match")
        before = self.ok("next")["decisionQueue"]
        self.assertEqual(before["open"], ["D1", "D2"])
        flags = review_flags(before, "Record independent questions")
        self.assertIn("--change", self.refused(*review, *areas))
        self.assertIn("--change", self.refused(*review, *areas, *flags[5:]))
        self.assertIn("repeated", self.refused(*review, *areas, *flags, *flags[:5]))
        self.ok(*review, *areas, *flags)
        self.assertIn("current", self.refused(*review, *areas, *flags))
        self.assertEqual(self.ok("next")["decisionQueue"]["askNext"], "D1")
        self.dispatch("other")
        self.finish("other")
        self.decide("render")
        self.decide("shown", "D1", "--where", "reply 1")
        self.decide("answer", "D1", "--source", "owner", "--where", "message", "--ruling", "Internal only")
        self.link_answer("D1", "design")
        self.assertIn("Translation", self.refused(*review))
        self.plan(*tasks, **plan)
        self.ok("sync", seen=False)
        after = self.ok("next")["decisionQueue"]
        self.assertEqual(after["gaps"], ["A1", "A3"])
        self.assertEqual(after["coverage"]["A4"]["detail"], "archive: dates match")
        self.assertIn("task:check", after["reconsider"])
        self.assertNotIn("D2", after["reconsider"])
        resolution = (*audience, "--area", "A3", "settled", "Internal reports need no translation")
        self.assertIn("stale", self.refused(*review, *resolution, *flags))
        fresh = review_flags(after, "Internal only, no translation")
        self.assertIn("--reconsider", self.refused(*review, *resolution, *fresh[:-4]))
        self.ok(*review, *resolution, *fresh)
        out = self.ok("next")
        self.assertIn("other", out["toIntegrate"])
        self.assertEqual(out["decisionQueue"]["askNext"], "D2")
        self.assertIn("present", [a["type"] for a in out["actions"]])
        original = self.host_file.read_bytes()
        ledger = ledger_bytes(self.ledger)
        self.original("message", "ruling", "External too", purpose="design", revision="v2")
        changed = self.ok("next")["decisionQueue"]
        self.assertEqual(changed["gaps"], ["A1"])
        self.assertIn("task:check", changed["reconsider"])
        self.assertNotIn("D2", changed["reconsider"])
        self.assertEqual(changed["coverage"]["A4"], after["coverage"]["A4"])
        self.assertEqual(ledger_bytes(self.ledger), ledger)
        self.host_file.write_bytes(original)
        self.assertFalse(self.ok("next")["decisionQueue"]["reviewRequired"])
        self.plan(*tasks, **{**plan, "goal": "Prepare a public report"})
        self.ok("sync", seen=False)
        goal = self.ok("next")["decisionQueue"]
        self.assertIn("D1", goal["reviewIds"])
        self.assertEqual(decisions.load(self.ledger)["entries"][0]["ruling"]["text"], "Internal only")
        self.assertIn("--change", self.refused(*review, *areas[:8], *resolution[4:], *areas[-4:]))

    def test_modified_handoff_at_the_same_path_reopens_only_its_basis(self):
        self.start(task("research"), decisionAreas=["Date", "Audience"],
                   outcomes=[{"outcome": "Confirm date", "criteria": ["A1"], "tasks": ["research"]}])
        self.dispatch("research")
        self.finish("research")
        self.ok("review-decisions", "--impact", "Read both sources", "--area", "A1", "fact", "source: June",
                "--area", "A2", "settled", "The request names readers")
        path = self.workspace / self.row("research")["handoffPath"]
        path.write_text(path.read_text() + "The event was actually in July.\n")
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual(queue["gaps"], ["A1"])
        self.assertEqual([c["id"] for c in queue["changes"]], ["result:research"])

    def seated_review(self, *tasks, **plan):
        """A reviewed run with a host, so claim-card works."""
        self.env.pop("ORCHESTRATE_STORE", None)
        self.start(*tasks, **plan)
        self.ok("review-decisions", "--impact", "Nothing to choose yet", *(
            part for i, _ in enumerate(plan.get("decisionAreas", []), 1)
            for part in ("--area", f"A{i}", "settled", "The request fixes this")))

    def claim(self, key, reject=False):
        return (self.refused if reject else self.ok)("claim-card", "--decision", key, "--writer", "lead",
                                                     "--seen", self.ok("next")["token"])

    def test_routine_work_needs_no_reason_and_leaves_an_unrelated_card_claimable(self):
        tasks = [task("report"), task("notes")]
        self.seated_review(*tasks, decisionAreas=["Format"],
                           outcomes=[{"outcome": "Report", "criteria": ["A1"], "tasks": ["report"]}])
        self.dispatch("report")
        self.finish("report")
        self.ask("notes")
        self.plan(*tasks, task("index"), decisionAreas=["Format"],
                  outcomes=[{"outcome": "Report", "criteria": ["A1"], "tasks": ["report"]}])
        self.ok("sync")
        out = self.ok("next")
        queue = out["decisionQueue"]
        self.assertEqual([c["id"] for c in queue["changes"]], ["D1", "plan"])
        self.assertEqual(queue["recorded"], {"task": 1, "result": 1, "work": 1})
        self.assertEqual(queue["gaps"], ["A1"])  # the result still reopens the design it bears on
        self.assertTrue(queue["reviewRequired"])
        self.assertEqual({"review-decisions", "present"} - {a["type"] for a in out["actions"]}, set())
        self.claim("D1")

    def test_only_a_card_resting_on_a_change_waits_and_batches_release_it(self):
        self.decide(*asked("Which audience?"))
        self.decide(*asked("Which wording?", after=["D1"]))
        self.decide(*asked("Which deadline?"))
        self.seated_review(task("report"), decisionIds=["D1", "D2", "D3"])
        self.decide("shown", "D1", "--where", "reply 1")
        self.decide("answer", "D1", "--source", "owner", "--where", "message", "--ruling", "Internal only")
        self.link_answer("D1", "design")
        self.decide(*asked("Which printer?", blocks=["demo/report"]))
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual((queue["heldCards"], queue["askNext"]), ({"D2": ["D1"]}, "D4"))
        self.assertIn("D2 waits for review-decisions on D1", self.claim("D2", reject=True))
        digests = {c["id"]: c["digest"] for c in queue["changes"]}
        self.assertEqual(set(digests), {"D1", "D4"})
        batch = ("review-decisions", "--impact", "Internal readers only",
                 "--change", "D1", digests["D1"], "retain", "Internal readers need no translation")
        self.assertIn("--reconsider", self.refused(*batch))
        saved = self.ok(*batch, "--reconsider", "D2", "retain", "Wording still needs choosing")
        self.assertEqual(saved["stillToReview"], 1)
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual(([c["id"] for c in queue["changes"]], queue["heldCards"]), (["D4"], {}))
        self.assertEqual(queue["changes"][0]["digest"], digests["D4"])

    def test_a_change_waiting_for_review_keeps_the_links_it_had_before_a_batch(self):
        self.decide(*asked("Which audience?"))
        self.decide(*asked("Which wording?", after=["D1"]))
        self.decide(*asked("Which deadline?"))
        self.seated_review(task("report"), decisionIds=["D1", "D2", "D3"])
        revised(self.decide, "edit", "D1", why="The brief names two audiences")
        revised(self.decide, "edit", "D3", why="The brief names two dates")
        self.decide("edit", "D2", "--after", "D3")
        queue = self.ok("next")["decisionQueue"]
        digest = next(c["digest"] for c in queue["changes"] if c["id"] == "D2")
        self.ok("review-decisions", "--impact", "Wording follows the date",
                "--change", "D2", digest, "revise", "Wording now follows the date")
        self.assertEqual(self.ok("next")["decisionQueue"]["heldCards"], {"D2": ["D1", "D3"]})

    def test_an_item_two_changes_affect_is_explained_once_with_the_last_of_them(self):
        self.decide(*asked("Which audience?"))
        self.decide(*asked("Which deadline?"))
        self.decide(*asked("Which wording?", after=["D1", "D2"]))
        self.seated_review(task("report"), decisionIds=["D1", "D2", "D3"])
        revised(self.decide, "edit", "D1", why="The brief names two audiences")
        revised(self.decide, "edit", "D2", why="The brief names two dates")
        digests = {c["id"]: c["digest"] for c in self.ok("next")["decisionQueue"]["changes"]}

        def batch(key):
            return ("review-decisions", "--impact", "Checked the brief", "--change", key, digests[key], "retain",
                    "The question itself still stands")
        self.ok(*batch("D1"))
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual((queue["reconsider"], queue["heldCards"]), (["D3"], {"D3": ["D2"]}))
        self.assertIn("D3", self.refused(*batch("D2")))
        self.ok(*batch("D2"), "--reconsider", "D3", "retain", "Wording fits both answers")
        self.assertFalse(self.ok("next")["decisionQueue"]["reviewRequired"])

    def test_a_new_ruling_reconsiders_what_it_cites_and_the_three_closest_by_words(self):
        for number, question in enumerate(("Which paint goes on the shed?", "Which delimiter splits the export columns?",
                                           "Which header names the export columns?", "Which order sorts export columns?",
                                           "Who buys lunch on Friday?"), 1):
            self.decide(*asked(question))
            self.decide("shown", f"D{number}", "--where", "reply 1")
            self.decide("answer", f"D{number}", "--source", "owner", "--where", "message", "--ruling", "Go ahead")
        self.decide(*asked("Which encoding do the export columns take, given D1?"))
        self.seated_review(task("report"), decisionIds=["D6"])
        self.decide("shown", "D6", "--where", "reply 2")
        self.decide("answer", "D6", "--source", "owner", "--where", "message", "--ruling", "Unicode")
        self.link_answer("D6", "design")
        out = self.ok("next")
        queue = out["decisionQueue"]
        self.assertEqual(queue["reconsider"], ["D1", "D2", "D3", "D4"])
        self.assertEqual((queue["heldForReview"], queue["heldCards"]), ([], {}))
        review = ("review-decisions", "--impact", "Exports are Unicode",
                  *(part for c in queue["changes"] for part in ("--change", c["id"], c["digest"], "retain",
                                                                 "The ruling stands as given")))
        self.assertIn("D2", self.refused(*review))
        self.ok(*review, *(part for ident in queue["reconsider"]
                           for part in ("--reconsider", ident, "retain", "Nothing about it changes")))
        self.assertEqual(self.ok("next")["decisionQueue"]["reconsider"], [])

    def test_work_on_one_outcome_leaves_other_work_under_the_same_area_alone(self):
        self.seated_review(task("report"), task("notes"), decisionAreas=["Format"],
                           outcomes=[{"outcome": "Report", "criteria": ["A1"], "tasks": ["report"]},
                                     {"outcome": "Notes", "criteria": ["A1"], "tasks": ["notes"]}])
        self.plan(task("report", scopedGoal="Report in two parts"), task("notes"), decisionAreas=["Format"],
                  outcomes=[{"outcome": "Report", "criteria": ["A1"], "tasks": ["report"]},
                            {"outcome": "Notes", "criteria": ["A1"], "tasks": ["notes"]}])
        self.ok("sync")
        queue = self.ok("next")["decisionQueue"]
        self.assertEqual(queue["gaps"], ["A1"])
        self.assertIn("task:report", queue["reconsider"])
        self.assertNotIn("task:notes", queue["reconsider"])

    def test_an_unlinked_question_is_named_before_and_at_the_claim(self):
        self.seated_review(task("report"))
        self.decide(*asked("Which printer?"))
        self.decide(*asked("Which venue?", blocks=["elsewhere/venue"]))
        start = datetime.fromisoformat(self.state()["run"]["startedAt"])
        west, east = timezone(timedelta(hours=-9)), timezone(timedelta(hours=9))
        ledger = decisions.load(self.ledger)
        ledger["entries"][0]["added"] = (start + timedelta(milliseconds=1)).astimezone(west).isoformat()
        decisions.save(self.ledger, ledger)
        self.decide(*asked("Which font?"))
        ledger = decisions.load(self.ledger)
        ledger["entries"][2]["added"] = (start - timedelta(hours=1)).astimezone(east).isoformat()  # before the run
        decisions.save(self.ledger, ledger)
        notices = " ".join(self.ok("next")["notices"])
        self.assertIn("Open D1 is not linked to this run", notices)
        self.assertNotIn("D2", notices)
        self.assertNotIn("D3", notices)
        self.assertIn("plan.decisionIds", self.claim("D1", reject=True))
        self.decide("withdraw", "D1", "--reason", "The office has one printer")
        self.assertIn("D1 is withdrawn", self.claim("D1", reject=True))
        self.assertIn("D9 is not in the ledger", self.claim("D9", reject=True))

    def test_merged_cycle_is_a_fault_even_when_one_parent_is_outside_the_run(self):
        self.ask("report")
        self.decide(*asked("Other?", after=["D1"]))
        self.start(task("report"))
        ledger = decisions.load(self.ledger)
        ledger["entries"][0]["after"] = ["D2"]
        decisions.save(self.ledger, ledger)
        self.assertIn("cycle", self.ok("next")["decisionQueue"]["fault"])
