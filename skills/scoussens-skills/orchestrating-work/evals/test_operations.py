"""Each host observation and recorder transition runs in a fresh process on disposable records."""

import json
import shutil
import subprocess
import sys

from test_acceptance import GoalRuns, WORKER
from test_run import SCRIPT, task


FIT = {"environment": "native", "tools": ["simulator"], "inputs": ["candidate"], "bytes": 80,
       "route": "transfer", "collect": "wait", "proves": ["R1"]}
ENV = {"name": "native", "tools": ["simulator"], "inputs": ["candidate"], "routes": ["transfer"],
       "collect": ["wait"], "proves": ["R1"], "locations": {"home": 50, "scratch": 100}, "scarce": True,
       "inspectedOutputs": True}
OUTPUT = {"owner": "dates", "origin": "created", "source": "build receipt 1", "environment": "native",
          "identity": "out", "generation": "1", "location": "home", "bytes": 40, "users": [], "evidence": [],
          "policy": "disposable", "personal": False, "shared": False, "liveInput": False, "present": True}


class Operations(GoalRuns):
    def inventory(self, *workers, **facts):
        path = self.root / "inventory.json"
        path.write_text(json.dumps({"workers": workers, **facts}))
        return self.ok("observe", "--source", "host", "--file", path, *self.writer())["observation"]

    def assignment(self, **extra):
        self.start({**self.research, **extra})
        self.enter()
        self.inventory(environments=[ENV])
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        title = self.ok("reserve", "--task", "dates")["title"]
        self.worker = {**WORKER, "handle": "T-one", "title": title, "archived": False,
                       "routes": ["transfer"], "collect": ["wait"]}
        self.call = ("dispatch", "--task", "dates", "--handle-id", "T-one", "--brief", brief,
                     "--route", "transfer", "--collect", "wait")

    def grant(self, ref, action, target):
        self.permission(ref, action, target)
        self.ok("grant", "--action", action, "--target", target, "--principal", "owner", "--authenticated",
                "--source-channel", "owner-direct", "--source-ref", ref, *self.writer())

    def test_launch_check_is_consumed_before_reply_and_only_absence_allows_retry(self):
        self.begin("one")
        self.enter()
        self.observe()
        self.grant("permission", "launch", "dates")
        intent = ("effect", "--intend", "launch", "--target", "dates")
        op = self.ok(*intent, *self.writer())["operation"]["id"]
        self.assertTrue(self.ok("effect", "--check", op, *self.writer())["authorized"])
        self.assertIn("already", self.refused("effect", "--check", op, *self.writer()))
        self.assertTrue(self.ok(*intent, *self.writer())["duplicate"])
        self.assertEqual(self.ok("next")["preflight"]["dates"]["fresh"]["kind"], "pending-effect")
        shutil.rmtree(self.workspace.parent)
        subprocess.run([sys.executable, "-B", SCRIPT, "restore", "--handle", "lead"], env=self.env,
                       check=True, capture_output=True)
        self.enter()
        self.observe()
        self.assertIn("uncertain", self.refused("effect", "--check", op, *self.writer()))
        self.assertIn(op, [h.get("op") for h in self.ok("reconcile")["holds"]])
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "host rejected launch", *self.writer())
        retry = self.ok(*intent, *self.writer())["operation"]["id"]
        self.assertNotEqual(retry, op)
        self.assertTrue(self.ok("effect", "--check", retry, *self.writer())["authorized"])
        self.ok("effect", "--settle", retry, "--outcome", "done", "--evidence", "host receipt 2", *self.writer())
        self.assertTrue(self.ok(*intent, *self.writer())["duplicate"])
        self.refused("effect", "--check", retry, *self.writer())

    def test_acknowledgement_is_not_a_send_and_a_lost_receipt_never_allows_a_duplicate(self):
        self.assignment()
        for wrong in ({"model": None}, {"effort": "low"}, {"queued": True}, {"state": "working"},
                      {"scarce": True}, {"collect": []}, {"routes": []}):
            self.inventory({**self.worker, **wrong})
            self.refused(*self.call, "--prepare")
            self.assertNotIn("send", self.row("dates")["reserved"])
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        self.enter()
        self.inventory(self.worker)
        self.assertIn("never resend", self.refused(*self.call, "--prepare"))
        self.assertIn("pending send", self.refused("adopt", "--handle-id", "T-one", "--note", "idle"))
        self.refused("release", "--task", "dates", "--evidence", "looks idle")
        self.refused("reserve", "--task", "dates")
        self.assertEqual(self.ok("next")["capacity"]["used"], 1)
        receipt = {"id": send["id"], "state": "received"}
        self.inventory({**self.worker, "delivery": receipt})
        self.refused(*self.call, "--evidence", "old reply")
        self.inventory({**self.worker, "state": "working", "delivery": {**receipt, "id": "previous"}})
        self.refused(*self.call)
        self.inventory({**self.worker, "delivery": {**receipt, "result": "reply-2"}})
        self.ok(*self.call, "--evidence", "reply-2")
        self.assertEqual(self.row("dates")["history"][0]["send"]["id"], send["id"])
        self.assertEqual(self.row("dates")["attempts"], 1)
        self.assertEqual(self.ok("reconcile")["inspections"]["dates"]["state"], "idle")

    def test_confirmed_non_delivery_keeps_the_idle_worker_in_the_pool(self):
        self.assignment()
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        self.enter()
        self.inventory({**self.worker, "delivery": {"id": send["id"], "state": "absent"}})
        self.ok("release", "--task", "dates", "--evidence", "message rejected")
        out = self.ok("next")
        self.assertEqual(out["capacity"]["used"], 1)
        self.assertEqual(out["toClose"][0]["agentId"], "T-one")
        self.assertEqual(self.row("dates")["attempts"], 0)

    def test_worker_listing_does_not_erase_a_limit_between_reservation_and_send(self):
        self.assignment()
        self.inventory(self.worker, profiles={"primary": {"state": "limited", "evidence": "quota exceeded"}})
        self.inventory(self.worker)
        self.assertIn("usage limit", self.refused(*self.call, "--prepare"))
        self.assertNotIn("send", self.row("dates")["reserved"])

    def test_a_new_ceiling_applies_before_send_without_charging_the_reservation_twice(self):
        self.assignment()
        for number, ceiling in enumerate((0, 1), 1):
            subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger",
                            self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", "How many starts?",
                            "--where", f"owner-{number}", "--at", f"2026-01-0{number}T12:00:00Z",
                            "--ruling", f"Limit starts to {ceiling}"], env=self.env, capture_output=True, check=True)
            decision = f"D{number}"
            self.link_answer(decision, "budget", ceiling=ceiling)
            budget = self.ok("budget", "--decision", decision, "--ceiling", ceiling, *self.writer())["launchBudget"]
            self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (0, 1, 0))
            self.inventory(self.worker)
            if ceiling == 0:
                self.assertIn(budget["reason"], self.refused(*self.call, "--prepare"))
                self.assertEqual(json.loads(self.last.stdout)["reason"]["kind"], "launch-budget")
                self.assertNotIn("send", self.row("dates")["reserved"])
        send = self.ok(*self.call, "--prepare")["send"]
        self.inventory({**self.worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.ok(*self.call)
        budget = self.ok("next")["launchBudget"]
        self.assertEqual((budget["used"], budget["reserved"], budget["remaining"]), (1, 0, 0))

    def test_prepared_transfer_allows_shared_work_in_a_sibling_before_the_receipt(self):
        self.assignment(pathsAllowed=["reports/**"])
        self.use("sibling")
        self.start(task("other", pathsAllowed=["reports/dates.md"]), rootSlug="sibling")
        self.assertIn("demo/dates", self.refused("reserve", "--task", "other"))
        self.use("demo")
        self.inventory(self.worker)
        send = self.ok(*self.call, "--prepare")["send"]
        self.use("sibling")
        self.ok("reserve", "--task", "other")
        self.dispatch("other", "--route", "shared")
        self.use("demo")
        self.inventory({**self.worker, "state": "working", "delivery": {"id": send["id"], "state": "received"}})
        self.ok(*self.call)

    def test_the_right_seat_does_not_make_a_contributor_independent(self):
        self.start(self.research, self.review)
        self.enter()
        self.observe()
        self.attempt("dates")
        handle = self.handles()[0]
        worker = {"handle": handle, "state": "idle", "archived": False, "routes": ["transfer"], "collect": ["wait"],
                  "model": self.row("review")["model"]}
        self.inventory(worker)
        self.assertEqual(self.ok("next")["preflight"]["review"]["reuse"][handle]["kind"], "independence")
        self.assertIn("independent", self.refused("reserve", "--task", "review", "--reuse", handle))

    def test_preflight_claims_only_safe_headroom_and_rechecks_at_send(self):
        self.start({**self.research, "fit": FIT}, {**self.research, "name": "second", "fit": FIT})
        self.enter()
        for missing in ("tools", "inputs", "routes", "collect", "proves"):
            self.inventory(environments=[{**ENV, missing: []}])
            out = self.ok("next")
            self.assertFalse(out["launchable"])
            self.refused("reserve", "--task", "dates")
            self.assertEqual(json.loads(self.last.stdout)["reason"], out["preflight"]["dates"]["fresh"])
        self.inventory(environments=[ENV])
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        brief = self.root / "work.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        reservation = self.ok("reserve", "--task", "dates")
        self.assertEqual(reservation["claim"]["location"], "scratch")
        self.assertEqual(self.ok("next")["preflight"]["second"]["fresh"]["shortfall"], 30)
        worker = {**WORKER, "handle": "T-one", "title": reservation["title"], "archived": False,
                  "routes": ["transfer"], "collect": ["wait"], "environment": "native"}
        call = ("dispatch", "--task", "dates", "--handle-id", "T-one", "--brief", brief,
                "--route", "transfer", "--collect", "wait", "--prepare")
        self.inventory({**worker, "environment": "portable"}, environments=[ENV])
        self.assertIn("required environment", self.refused(*call))
        self.inventory(worker, environments=[{**ENV, "locations": {"scratch": 79}}])
        self.assertIn("1 more byte at scratch", self.refused(*call))
        self.inventory(worker, environments=[ENV])
        self.ok(*call)

    def test_sibling_claim_holds_space_and_protects_its_input(self):
        self.start({**self.research, "fit": FIT})
        self.use("sibling")
        self.start({**self.research, "fit": FIT}, rootSlug="sibling")
        self.enter()
        self.inventory(environments=[ENV])
        self.ok("reserve", "--task", "dates")
        self.use("demo")
        incoming = {**OUTPUT, "identity": "candidate"}
        target = next(iter(self.inventory(environments=[ENV], resources=[incoming])["resources"]))
        self.assertEqual(self.ok("next")["preflight"]["dates"]["fresh"]["shortfall"], 30)
        self.grant("release", "delete", target)
        self.assertIn("reserved assignment", self.refused("effect", "--intend", "delete", "--target", target, *self.writer()))

    def test_disposal_requires_an_exact_grant_rechecks_users_and_survives_an_interruption(self):
        self.start({**self.research, "fit": FIT})
        self.enter()
        env = {**ENV, "locations": {"home": 50}}
        def observe(**updates):
            return self.inventory(environments=[env], resources=[{**OUTPUT, **updates}])
        target = next(iter(observe()["resources"]))
        effect = ("effect", "--intend", "delete", "--target", target)
        self.grant("blanket", "delete", "*")
        self.assertIn("no authenticated grant", self.refused(*effect, *self.writer()))
        self.grant("specific", "delete", target)
        for protection in ({"personal": True}, {"liveInput": True}, {"shared": True},
                           {"users": ["worker"]}, {"evidence": ["only screenshot"]}):
            observe(**protection)
            self.assertEqual(self.ok("next")["preflight"]["dates"]["fresh"]["candidates"], [])
            self.assertIn("protected", self.refused(*effect, *self.writer()))
        observe()
        self.assertEqual(self.ok("next")["preflight"]["dates"]["fresh"]["candidates"], [target])
        op = self.ok(*effect, *self.writer())["operation"]["id"]
        check = ("effect", "--check", op)
        self.refused(*check, *self.writer())
        observe(users=["worker"])
        self.refused(*check, *self.writer())
        observe()
        self.ok(*check, *self.writer())
        self.refused(*check, *self.writer())
        self.enter()
        observed = observe(generation="2")
        settle = ("effect", "--settle", op, "--outcome", "done", "--evidence")
        self.refused(*settle, observed["id"], *self.writer())
        self.assertEqual(self.ok("next")["preflight"]["dates"]["fresh"]["kind"], "pending-effect")
        self.refused(*check, *self.writer())
        self.inventory(environments=[ENV], resources=[OUTPUT])
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        gone = observe(present=False)
        action, = [a for a in self.ok("reconcile")["actions"] if a.get("op") == op]
        self.assertEqual((action["outcome"], action["evidence"]), ("done", gone["id"]))
        self.ok(*settle, gone["id"], *self.writer())
        self.assertFalse(self.ok("next")["pendingEffects"])

    def test_retention_expires_and_closure_protects_evidence_and_unknown_workers(self):
        self.start(self.research, self.review)
        self.enter()
        self.observe()
        self.attempt("dates")
        handle = self.handles()[0]
        self.ok("classify", "--handle-id", handle, "--as", "retained", "--until", "task:review",
                "--note", "answer questions", *self.writer())
        self.assertEqual(self.ok("reconcile")["idle"][handle], "retained")
        self.assertEqual(self.ok("next")["capacity"]["used"], 1)
        self.assertFalse(self.ok("next")["toClose"])
        self.attempt("review")
        self.assertIn(handle, [item["agentId"] for item in self.ok("next")["toClose"]])
        self.grant("archive", "archive", "*")
        archive = ("effect", "--intend", "archive", "--target")
        self.inventory({**WORKER, "handle": handle, "archived": False, "uniqueEvidence": ["source"]},
                       {**WORKER, "handle": "unknown", "archived": False})
        self.assertIn("unique evidence", self.refused(*archive, handle, *self.writer()))
        self.assertIn("unknown", self.refused(*archive, "unknown", *self.writer()))
        self.observe()
        op = self.ok(*archive, handle, *self.writer())["operation"]["id"]
        self.ok("effect", "--check", op, *self.writer())
        self.enter()
        self.inventory()
        self.refused("effect", "--settle", op, "--outcome", "absent", "--evidence", "missing", *self.writer())
        self.archived.add(handle)
        self.observe()
        self.ok("effect", "--settle", op, "--outcome", "done", "--evidence", "host", *self.writer())
        self.assertEqual(self.ok("next")["capacity"]["used"], 1)
