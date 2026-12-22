"""Worker lifecycle and authority: seats, grants, epochs, observations, operations, reconciliation.
Run with python3 -B -m unittest discover -s <this directory> -v."""

from pathlib import Path
import json
import shlex
import subprocess
import sys
import unittest

from test_run import SCRIPT, SONNET, OPUS, PASS, Workspace, ago, task

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.dont_write_bytecode = True
import lifecycle as lc  # noqa: E402

SETTINGS = {"seats": {"worker": f"{SONNET}@high", "worker_mechanical": "anthropic/claude-haiku-5-5@medium",
                      "worker_judgment": f"{OPUS}@medium", "verifier": f"{OPUS}@medium", "sublead": f"{OPUS}@high"}}
ASK = {"pushBranches": False, "openPullRequest": False, "offLimits": [], "closeWorkers": False}
OWNER = ("--principal", "owner", "--source-channel", "owner-direct", "--authenticated")


class Seats(unittest.TestCase):
    def test_a_seat_class_resolves_to_the_frozen_model_and_effort_with_its_reason(self):
        seat = lc.resolve_seat({"name": "a", "seat": "mechanical"}, SETTINGS)
        self.assertEqual((seat["key"], seat["modelName"], seat["effort"]),
                         ("worker_mechanical", "anthropic/claude-haiku-5-5", "medium"))
        self.assertIn("repetitive", seat["reason"])
        mine = lc.resolve_seat({"name": "a", "seat": "judgment", "seatReason": "two designs compete"}, SETTINGS)
        self.assertEqual((mine["model"], mine["reason"]), (f"{OPUS}@medium", "two designs compete"))

    def test_a_model_that_disagrees_with_the_seat_or_an_unknown_seat_is_refused(self):
        with self.assertRaisesRegex(lc.LifecycleError, "drop model or change the seat"):
            lc.resolve_seat({"name": "a", "seat": "standard", "model": f"{OPUS}@high"}, SETTINGS)
        with self.assertRaisesRegex(lc.LifecycleError, "neither a seat class"):
            lc.resolve_seat({"name": "a", "seat": "genius"}, SETTINGS)

    def test_a_plan_from_before_seats_keeps_its_model(self):
        seat = lc.resolve_seat({"name": "a", "model": f"{SONNET}@high"}, SETTINGS)
        self.assertEqual((seat["seat"], seat["model"], seat["reason"]),
                         ("standard", f"{SONNET}@high", "the plan names this model directly"))


class Authority(unittest.TestCase):
    def test_pushes_to_one_target_serialize_and_deduplicate_by_commit(self):
        data = lc.empty()
        def push(commit):
            return lc.intend(data, "push", "origin/work", "grant", commit=commit)
        first, new = push("a" * 40)
        self.assertTrue(new)
        self.assertEqual(push("b" * 40), (first, False))
        lc.settle(data, first["id"], "done", "remote shows first commit")
        self.assertEqual(push("a" * 40), (first, False))
        second, new = push("b" * 40)
        self.assertTrue(new)
        lc.start_epoch(data, "lead")
        self.assertEqual(push("c" * 40), (second, False))
        self.assertEqual(second["status"], "uncertain")

    def grant(self, data, channel="owner-direct", authenticated=True, **extra):
        return lc.record_grant(data, "owner", "archive", "T-1", {"channel": channel, "ref": "msg-1"},
                               authenticated=authenticated, **extra)

    def test_relayed_or_unauthenticated_instructions_are_quoted_and_authorize_nothing(self):
        data = lc.empty()
        self.assertEqual(self.grant(data, channel="relay")[0], "quoted")
        self.assertEqual(self.grant(data, channel="handoff")[0], "quoted")
        self.assertEqual(self.grant(data, authenticated=False)[0], "quoted")
        self.assertEqual((len(data["grants"]), len(data["quoted"])), (0, 3))
        self.assertFalse(lc.authorize(None, "archive", "T-1", data["grants"])[0])

    def test_a_prohibition_wins_and_expired_or_revoked_grants_stop_authorizing(self):
        data = lc.empty()
        _, grant = self.grant(data, at=ago(60), until=ago(-60))
        self.assertTrue(lc.authorize(None, "archive", "T-1", data["grants"])[0])
        self.assertFalse(lc.authorize(None, "archive", "T-1", data["grants"], at=ago(-61))[0])
        lc.record_grant(data, "owner", "*", "T-*", {"channel": "owner-direct", "ref": "msg-2"}, effect="deny",
                        authenticated=True)
        ok, why, _ = lc.authorize(None, "archive", "T-1", data["grants"])
        self.assertEqual((ok, why.split(" ")[1]), (False, "prohibited"))
        data["grants"] = [grant]
        lc.revoke(data, grant["id"], "msg-3")
        self.assertIn("revoked", lc.authorize(None, "archive", "T-1", data["grants"])[1])

    def test_determination_or_plan_authority_never_grants_publishing(self):
        legacy = {"closeWorkers": True, "pushBranches": True}
        self.assertTrue(lc.authorize(None, "archive", "T-1", [], legacy=legacy)[0])
        self.assertFalse(lc.authorize(None, "publish", "site", [], legacy=legacy)[0])
        self.assertFalse(lc.authorize(None, "archive", "T-1", [], legacy={"closeWorkers": False})[0])


class Lifecycle(Workspace):
    """The recorder's lifecycle commands against a run, as a lead calls them."""

    settings = SETTINGS

    def cli(self, command, *args, writer="lead", seen=True):
        argv = [sys.executable, "-B", str(SCRIPT), command, str(self.workspace), *map(str, args)]
        if command == "dispatch" and "--brief" not in args:
            argv += ["--brief", str(self.brief(args[args.index("--task") + 1], writer))]
        if command not in ("next", "reconcile", "check"):
            argv += ["--writer", writer]
            if seen and command not in ("init", "sync"):  # sync of an edited plan takes no token
                argv += ["--seen", self.cli("next")["token"]]
        if command == "init":
            argv += ["--root", str(self.root)]
        self.last = subprocess.run(argv, capture_output=True, text=True, env=self.env)
        if self.last.returncode != 0:
            return self.last.stderr
        return json.loads(self.last.stdout)

    def ok(self, command, *args, **kwargs):
        out = self.cli(command, *args, **kwargs)
        self.assertEqual(self.last.returncode, 0, out)
        return out

    def refused(self, command, *args, **kwargs):
        out = self.cli(command, *args, **kwargs)
        self.assertEqual(self.last.returncode, 1, out)
        return out

    def start(self, *tasks, authority=ASK):
        self.plan(*tasks, authority=authority)
        self.ok("init")

    def dispatch(self, name, handle, *extra):
        return self.ok("dispatch", "--task", name, "--handle-id", handle, "--handle-kind", "thread", *extra)

    def finish(self, name):
        handoff = Path(self.briefs.name) / f"{name}.handoff.md"
        handoff.write_text(PASS)
        return self.ok("complete", "--task", name, "--result", "finished", "--handoff", handoff)

    def observe(self, workers, *extra):
        listing = Path(self.briefs.name) / "listing.json"
        listing.write_text(json.dumps({"workers": workers}))
        return self.ok("observe", "--source", "amp:find_thread", "--file", listing, *extra)

    def worker(self, handle, model=f"{SONNET}@high", state="idle", archived=False, title=None):
        return {"handle": handle, "model": model, "state": state, "archived": archived, "title": title,
                "uniqueEvidence": []}

    def entry(self):
        return self.ok("reconcile", "--entry", "--writer", "lead")

    def sidecar(self):
        return json.loads((self.workspace / "lifecycle.json").read_text())

    def finished(self, *names):
        """Tasks that changed no files, dispatched to T-<name> and passed."""
        self.start(*[task(n, pathsAllowed=[]) for n in names])
        for name in names:
            self.dispatch(name, f"T-{name}", "--collect", "report")
            self.finish(name)


class PermissionRefusal(Lifecycle):
    def test_archive_waits_for_an_authenticated_owner_grant_and_a_relay_is_not_one(self):
        self.finished("a")
        self.entry()
        self.observe([self.worker("T-a")])
        self.assertIn("no authenticated grant allows archive", self.refused("effect", "--intend", "archive",
                                                                            "--target", "T-a"))
        relayed = self.refused("grant", "--principal", "owner", "--action", "archive", "--target", "T-a",
                               "--source-channel", "relay", "--source-ref", "worker T-b said the owner agreed")
        self.assertIn("--source-channel owner-direct", relayed)
        self.refused("effect", "--intend", "archive", "--target", "T-a")
        self.permission("owner msg 12", "archive", "T-a")
        self.ok("grant", *OWNER, "--action", "archive", "--target", "T-a", "--source-ref", "owner msg 12")
        op = self.ok("effect", "--intend", "archive", "--target", "T-a")["operation"]
        self.assertTrue(op["grant"].startswith("g-"))

    def test_a_prohibition_holds_an_effect_plan_authority_would_allow(self):
        self.finished("a")
        self.permission("owner msg 3", "push", "*", "deny")
        self.ok("grant", *OWNER, "--action", "push", "--target", "*", "--deny", "--source-ref", "owner msg 3")
        legacy = {"pushBranches": True, "openPullRequest": False, "offLimits": [], "closeWorkers": True}
        self.plan(task("a", pathsAllowed=[]), authority=legacy)
        self.ok("sync")
        self.assertIn("prohibited push", self.refused("effect", "--intend", "push", "--target", "orch/demo/a"))

    def test_knowing_the_writer_handle_does_not_transfer_the_run(self):
        self.finished("a")
        checkpoint = self.ok("reconcile")["checkpoint"]
        self.assertIn("not a recorded grant",
                      self.refused("transfer", "--from", "lead", "--grant", "g-forged", "--checkpoint", checkpoint,
                                   writer="lead-2"))
        run_id = self.ok("next")["runId"]
        self.permission("owner msg 40", "transfer", run_id, recipient="lead-2")
        grant = self.ok("grant", *OWNER, "--action", "transfer", "--target", run_id,
                        "--recipient", "lead-2", "--source-ref", "owner msg 40")["grant"]
        self.assertIn("exact new writer", self.refused("transfer", "--from", "lead", "--grant", grant["id"],
                                                       "--checkpoint", checkpoint, writer="other"))
        self.assertIn("does not match", self.refused("transfer", "--from", "lead", "--grant", grant["id"],
                                                     "--checkpoint", "0" * 16, writer="lead-2"))
        checkpoint = self.ok("reconcile")["checkpoint"]
        moved = self.ok("transfer", "--from", "lead", "--grant", grant["id"], "--checkpoint", checkpoint,
                        writer="lead-2")
        self.assertEqual((moved["writer"], moved["ownership"]["revision"]), ("lead-2", 2))
        self.assertIn("fenced out", self.refused("takeover", "--from", "lead-2", writer="lead"))
        # The new writer acts only after opening its own epoch.
        self.assertIn("reconcile --entry", self.refused("effect", "--intend", "push", "--target", "x",
                                                         writer="lead-2"))


class Freshness(Lifecycle):
    def setUp(self):
        super().setUp()
        self.finished("a")
        self.permission("owner msg 7", "archive", "T-*")
        self.ok("grant", *OWNER, "--action", "archive", "--target", "T-*", "--source-ref", "owner msg 7")

    def test_an_observation_past_its_limit_does_not_justify_closing(self):
        self.entry()
        self.observe([self.worker("T-a")], "--observed-at", ago(30), "--fresh-minutes", "15")
        self.assertIn("minutes old", self.refused("effect", "--intend", "archive", "--target", "T-a"))

    def test_an_observation_from_an_earlier_epoch_does_not_count(self):
        self.entry()
        self.observe([self.worker("T-a")])
        self.entry()
        self.assertIn("no observation of it in this epoch",
                      self.refused("effect", "--intend", "archive", "--target", "T-a"))

    def test_an_observation_made_before_the_worker_last_changed_does_not_count(self):
        self.entry()
        self.observe([self.worker("T-a")], "--observed-at", ago(5))
        self.assertIn("predates its change", self.refused("effect", "--intend", "archive", "--target", "T-a"))

    def test_a_partial_listing_is_not_evidence_that_a_worker_is_gone(self):
        self.entry()
        self.observe([], "--partial")
        found = self.ok("reconcile")
        self.assertEqual((found["observation"], found["discrepancies"]), (None, []))
        self.assertIn("partial", found["observationGap"])


class DuplicateEffects(Lifecycle):
    def setUp(self):
        super().setUp()
        self.finished("a")
        self.permission("owner msg 9", "archive", "T-a")
        self.ok("grant", *OWNER, "--action", "archive", "--target", "T-a", "--source-ref", "owner msg 9")
        self.entry()
        self.observe([self.worker("T-a")])

    def test_a_repeated_intent_returns_the_same_operation(self):
        first = self.ok("effect", "--intend", "archive", "--target", "T-a")
        again = self.ok("effect", "--intend", "archive", "--target", "T-a")
        self.assertEqual((first["duplicate"], again["duplicate"], again["operation"]["id"]),
                         (False, True, first["operation"]["id"]))
        self.assertEqual(len(self.sidecar()["operations"]), 1)

    def test_an_interruption_before_execution_holds_then_settles_absent_and_runs_once(self):
        op = self.ok("effect", "--intend", "archive", "--target", "T-a")["operation"]["id"]
        self.entry()  # the lead lost its context before archiving: the intent has no receipt
        held = self.ok("reconcile")
        self.assertEqual([h.get("op") for h in held["holds"]], [op])
        self.assertIn("is uncertain", self.refused("effect", "--check", op))
        self.observe([self.worker("T-a")])
        settle = [a for a in self.ok("reconcile")["actions"] if a["do"] == "settle"]
        self.assertEqual([(a["op"], a["outcome"]) for a in settle], [(op, "absent")])
        self.ok("effect", "--settle", op, "--outcome", "absent", "--evidence", "listing shows it open")
        again = self.ok("effect", "--intend", "archive", "--target", "T-a")
        self.assertNotEqual(again["operation"]["id"], op)
        self.ok("effect", "--check", again["operation"]["id"])

    def test_an_interruption_after_execution_is_settled_from_the_host_and_never_repeated(self):
        op = self.ok("effect", "--intend", "archive", "--target", "T-a")["operation"]["id"]
        self.assertIn("archived: true",
                      self.refused("effect", "--settle", op, "--outcome", "done", "--evidence", "I archived it"))
        self.entry()  # archived on the host, then the context was lost before the receipt
        self.observe([self.worker("T-a", archived=True)])
        first, second = self.ok("reconcile"), self.ok("reconcile")
        self.assertEqual((first["actions"], first["holds"]), (second["actions"], second["holds"]))
        self.assertEqual([(a["do"], a.get("outcome")) for a in first["actions"]], [("settle", "done")])
        done = self.ok("effect", "--settle", op, "--outcome", "done", "--evidence", "listing at entry 2")
        self.assertTrue(done["recordedClose"])
        self.assertEqual(self.ok("next")["toClose"], [])
        repeat = self.ok("effect", "--intend", "archive", "--target", "T-a")
        self.assertEqual((repeat["duplicate"], len(self.sidecar()["operations"])), (True, 1))


class ArchiveReceipts(Lifecycle):
    settings = {**SETTINGS, "limits": {"concurrent": 8}}

    def test_one_record_per_worker_in_one_batch_even_after_reentry(self):
        names = [f"work{i}" for i in range(6)]
        tasks = [task(n, pathsAllowed=[]) for n in [*names, "check"]]
        self.start(*tasks)
        self.entry()
        for name in names:
            self.dispatch(name, f"T-{name}", "--collect", "report")
            self.finish(name)
        self.ok("classify", "--handle-id", "T-work0", "--as", "retained", "--note", "source questions",
                "--until", "task:check")
        self.dispatch("check", "T-live", "--collect", "report")
        handles = [f"T-{n}" for n in names]
        workers = [{"handle": h, "archived": True} for h in [*handles, "T-live", "T-unknown"]]
        obs = self.observe(workers)["observation"]["id"]
        action, = [a for a in self.ok("reconcile")["actions"] if a["do"] == "record-close"]
        self.assertEqual(action["handles"], handles)
        before = self.state()["run"]["revision"]
        result = subprocess.run(shlex.split(action["command"]), env=self.env, capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)["recorded"], handles)
        self.assertEqual(self.sidecar()["archiveReceipts"], dict.fromkeys(handles, obs))
        self.assertEqual(self.sidecar()["grants"], [])
        self.assertEqual(self.sidecar()["operations"], [])
        self.assertFalse(self.row("check")["history"][0]["closed"])
        for name in names:
            self.assertFalse(self.row(name)["history"][0]["closed"]["ownerAgreed"])
        self.entry()
        self.observe(workers)
        self.assertEqual(self.ok("record-close", "--evidence", obs)["recorded"], [])
        self.assertFalse([a for a in self.ok("reconcile")["actions"] if a["do"] in ("archive", "record-close")])
        self.assertEqual(self.state()["run"]["revision"], before + 1)
        self.assertEqual(self.sidecar()["operations"], [])

    def test_only_current_complete_positive_evidence_can_close_a_worker(self):
        self.finished("a")
        self.entry()
        archived = {"handle": "T-a", "archived": True}
        for workers, flags in (([], []), ([{"handle": "T-a"}], []), ([archived], ["--partial"]),
                               ([archived], ["--observed-at", ago(30)]), ([{**archived, "state": "working"}], [])):
            obs = self.observe(workers, *flags)["observation"]["id"]
            self.refused("record-close", "--evidence", obs)
        obs = self.observe([archived])["observation"]["id"]
        self.observe([self.worker("T-a")], "--scope", "handle:T-a")
        self.refused("record-close", "--evidence", obs)
        obs = self.observe([archived])["observation"]["id"]
        self.entry()
        self.refused("record-close", "--evidence", obs)
        self.assertIsNone(self.row("a")["history"][0]["closed"])

    def test_retention_follows_a_chain_and_both_successors(self):
        a, old, middle, left, right = [task(name, pathsAllowed=[]) for name in ("a", "old", "middle", "left", "right")]
        self.start(a, old)
        self.dispatch("a", "T-a")
        self.finish("a")
        self.ok("classify", "--handle-id", "T-a", "--as", "retained", "--note", "source questions", "--until", "task:old")
        self.plan(a, {**old, "supersededBy": ["middle"]}, {**middle, "supersededBy": ["left", "right"]}, left, right)
        self.ok("sync")
        for name, pending in (("left", ["task:left", "task:right"]), ("right", ["task:right"])):
            view = self.ok("next")
            self.assertEqual(view["obligations"]["retained"][0]["pending"], pending)
            self.assertNotIn("T-a", [i["agentId"] for i in view["toClose"]])
            self.dispatch(name, f"T-{name}")
            self.finish(name)
        self.assertIn("T-a", [i["agentId"] for i in self.ok("next")["toClose"]])


class ModelMismatch(Lifecycle):
    def setUp(self):
        super().setUp()
        self.start(task("a", pathsAllowed=[]))
        self.dispatch("a", "T-a", "--collect", "report")
        self.entry()

    def test_a_worker_on_another_model_is_a_discrepancy_until_reassigned_or_excepted(self):
        self.observe([self.worker("T-a", model=f"{OPUS}@max", state="working")])
        found = self.ok("reconcile")
        self.assertEqual([(d["kind"], d["recorded"], d["observed"]) for d in found["discrepancies"]],
                         [("model-mismatch", f"{SONNET}@high", f"{OPUS}@max")])
        self.assertEqual([a["do"] for a in found["actions"]], ["reassign-or-except"])
        self.ok("except", "--task", "a", "--reason", "the seat's model was unavailable; owner accepted Opus")
        self.assertEqual(self.ok("reconcile")["discrepancies"], [])

    def test_an_unreported_model_is_unverified_not_compliant(self):
        self.observe([self.worker("T-a", model=None, state="working")])
        found = self.ok("reconcile")
        self.assertEqual((found["discrepancies"], [u["handle"] for u in found["modelUnverified"]]), ([], ["T-a"]))


class Reconciliation(Lifecycle):
    def test_a_reserved_launch_found_on_the_host_is_recorded_not_launched_again(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]))
        title = self.ok("reserve", "--task", "a")["title"]
        self.ok("reserve", "--task", "b")
        self.entry()
        held = self.ok("reconcile")
        self.assertEqual(sorted(h["task"] for h in held["holds"]), ["a", "b"])
        self.observe([self.worker("T-new", title=title, state="working")])
        acts = {a["task"]: a for a in self.ok("reconcile")["actions"]}
        self.assertEqual((acts["a"]["do"], acts["a"]["handle"], acts["b"]["do"]), ("dispatch", "T-new", "release"))
        self.assertIn("--handle-id T-new", acts["a"]["command"])

    def test_a_worker_missing_from_a_full_listing_is_flagged_not_closed(self):
        self.finished("a")
        self.entry()
        self.observe([])
        found = self.ok("reconcile")
        self.assertEqual([(d["kind"], d["handle"]) for d in found["discrepancies"]], [("missing", "T-a")])
        self.assertEqual(found["counts"]["finishedStillOpen"], 1)

    def test_a_running_attempt_with_no_wake_route_is_an_unsafe_yield(self):
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]))
        self.dispatch("a", "T-a", "--collect", "report")
        self.dispatch("b", "T-b", "--collect", "check")
        self.assertEqual([w["task"] for w in self.ok("reconcile")["wake"]], ["b"])
        self.permission("owner msg 2", "monitor", "T-b")
        self.ok("grant", *OWNER, "--action", "monitor", "--target", "T-b", "--source-ref", "owner msg 2")
        self.assertEqual(self.ok("reconcile")["wake"], [])

    def test_other_runs_under_the_root_share_the_worker_pool(self):
        self.settings = {**SETTINGS, "limits": {"concurrent": 2}}
        self.setUp()  # the settings file is written in setUp
        other = self.root / ".orchestrate" / "other"
        other.mkdir(parents=True)
        mine, self.workspace = self.workspace, other
        self.start(task("x", pathsAllowed=[]), task("y", pathsAllowed=[]))
        self.dispatch("x", "T-x")
        self.workspace = mine
        self.start(task("a", pathsAllowed=[]), task("b", pathsAllowed=[]))
        self.dispatch("a", "T-a")
        self.assertIn("share one pool", self.refused("reserve", "--task", "b"))
        self.assertEqual(self.ok("reconcile")["capacity"]["used"], 2)


class IncidentReplay(Lifecycle):
    """Anonymized from a real run: ten open child threads, seven of them on record, three not, and four
    finished ones whose closing needs the owner. Reconciling twice must launch and archive nothing twice."""

    settings = {**SETTINGS, "limits": {"concurrent": 10}}

    def setUp(self):
        super().setUp()
        names = [f"c{i}" for i in range(1, 8)]
        self.start(*[task(n, pathsAllowed=[]) for n in names])
        for n in names:
            self.dispatch(n, f"T-{n}", "--collect", "report")
        for n in names[:4]:
            self.finish(n)
        self.entry()
        self.observe([self.worker(f"T-{n}", state="idle" if n in names[:4] else "working") for n in names]
                     + [self.worker(f"T-x{i}", title=f"untitled {i}") for i in range(1, 4)], "--pages", "2")

    def test_reconciling_twice_reports_the_same_obligations_and_takes_no_effect(self):
        first, second = self.ok("reconcile"), self.ok("reconcile")
        for key in ("discrepancies", "unmatched", "holds", "pendingApprovals", "actions", "counts"):
            self.assertEqual(first[key], second[key], key)
        self.assertEqual(first["counts"], {"openWorkers": 10, "finishedStillOpen": 4, "reserved": 0,
                                           "pendingApprovals": 4, "retained": 0, "unknown": 3,
                                           "uncertainOperations": 0})
        self.assertEqual([(a["do"], a.get("handles")) for a in first["actions"]],
                         [("ask-owner", ["T-c1", "T-c2", "T-c3", "T-c4"])])
        self.assertEqual(self.sidecar()["operations"], [])

    def test_unknown_children_are_never_closed_and_approved_ones_archive_once(self):
        self.assertIn("never close an unknown worker",
                      self.refused("effect", "--intend", "archive", "--target", "T-x1"))
        self.ok("classify", "--handle-id", "T-x2", "--as", "unrelated", "--note", "another project's thread")
        for part, target in (("1", "T-c1"), ("2", "T-c2")):
            self.original("owner msg 21", "grant", "Archive both workers", action="archive", target=target,
                          effect="allow", part=part)
            self.ok("grant", *OWNER, "--action", "archive", "--target", target, "--source-ref", "owner msg 21", "--part", part)
        found = self.ok("reconcile")
        self.assertEqual(sorted(a["handle"] for a in found["actions"] if a["do"] == "archive"), ["T-c1", "T-c2"])
        self.assertEqual((found["counts"]["pendingApprovals"], found["counts"]["unknown"],
                          found["counts"]["openWorkers"]), (2, 2, 9))
        for handle in ("T-c1", "T-c2", "T-c1", "T-c2"):
            self.ok("effect", "--intend", "archive", "--target", handle)
        self.assertEqual(len(self.sidecar()["operations"]), 2)
        after = self.ok("reconcile")
        self.assertEqual([a["do"] for a in after["actions"] if a["do"] == "archive"], [])


if __name__ == "__main__":
    unittest.main()
