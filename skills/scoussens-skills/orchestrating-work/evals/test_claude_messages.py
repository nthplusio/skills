"""Owner controls and card answers read from a Claude Code session file. Row shapes were recorded from real sessions on 2.1.358."""

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import unittest
import uuid

from test_acceptance import GoalRuns
import test_intake
from test_run import DECISIONS, SCRIPT, action, as_recorded, asked, decided, keep_version_7, revised
import decisions  # test_run puts scripts/ on the path

SESSION = "11111111-1111-4111-8111-111111111111"
HUMAN = {"kind": "human"}


class ClaudeSession(GoalRuns):
    harness = "Claude Code"

    def setUp(self):
        super().setUp()
        for name in ("ORCHESTRATE_OBSERVATIONS", "AMP_CURRENT_THREAD_ID", "AMP_USER_ID"):
            self.env.pop(name, None)
        home = Path(self.briefs.name) / "claude"
        self.file = home / "projects" / "-repo" / f"{SESSION}.jsonl"
        self.file.parent.mkdir(parents=True)
        self.env.update(CLAUDE_CONFIG_DIR=str(home), CLAUDE_CODE_SESSION_ID=SESSION)
        self.rows = []
        self.goal = self.begin("one")["goal"]

    def run_cli(self, *args, **kwargs):
        return super().run_cli(*args, **{"writer": SESSION, **kwargs})

    def writer(self):
        return "--writer", SESSION, "--seen", self.ok("next")["token"]

    def add(self, **fields):
        row = {"parentUuid": self.rows[-1]["uuid"] if self.rows else None, "isSidechain": False,
               "uuid": str(uuid.uuid4()), "timestamp": datetime.now(timezone.utc).isoformat(), "userType": "external", "entrypoint": "cli",
               "sessionId": SESSION, "version": "2.1.358", **fields}
        self.rows.append(row)
        self.save()
        return row["uuid"]

    def save(self):
        self.file.write_text("".join(json.dumps(row) + "\n" for row in self.rows))

    def say(self, words, **fields):
        return self.add(**{"type": "user", "message": {"role": "user", "content": words}, "origin": HUMAN,
                           "promptSource": "typed", "turnOrigin": "human", **fields})

    def queue(self, words, **fields):
        return self.add(type="attachment", attachment={"type": "queued_command", "prompt": words, "origin": HUMAN,
                                                       "commandMode": "prompt", "humanTurn": True, **fields})

    def grant(self, ref, action="push", target="feature", *flags, call=None):
        return (call or self.ok)("grant", "--source-channel", "owner-direct", "--authenticated", "--action", action,
                                 "--target", target, "--source-ref", ref, "--principal", "local-user", *flags, *self.writer())

    def control(self, kind, ref, words, *flags, scope="goal", call=None):
        return (call or self.ok)("record", "--kind", kind, "--scope", scope, "--principal", "local-user",
                                 "--source-ref", ref, "--text", words, *flags, *self.writer())

    def allowed(self, action="push", target="feature"):
        done = self.run_cli("effect", "--intend", action, "--target", target, *self.writer())
        if done.returncode == 0:
            self.ok("effect", "--settle", json.loads(done.stdout)["operation"]["id"], "--outcome", "failed",
                    "--evidence", "only asked", *self.writer())
        else:
            self.assertRegex(done.stderr, "grant|prohibited|cancel")
        return done.returncode == 0

    def reserve(self, call=None):
        subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root, "--handle", SESSION],
                       env=self.env, capture_output=True, check=True)
        self.observe()
        self.ok("review-decisions", "--impact", "No outstanding choices for this finding", "--area", "R1", "settled",
                "Neither source provides a reliable date")
        self.assertEqual(self.quality("brief", "--task", "dates").returncode, 0)
        return (call or self.ok)("reserve", "--task", "dates")

    def sources(self):
        done = subprocess.run([sys.executable, "-B", SCRIPT.with_name("intake.py"), "claude-sources", self.workspace],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn(self.goal, done.stdout)
        return {m["id"]: m["kind"] for m in json.loads(done.stdout)}


class ClaudeMessages(ClaudeSession):
    def test_typed_and_queued_approvals_count_and_the_scope_comes_from_the_message(self):
        words = f"Allow push on feature for goal {self.goal} run one"
        for send in (self.say, self.queue):
            with self.subTest(send=send.__name__):
                ref = send(words)
                self.assertEqual(self.sources()[ref], "grant")
                self.grant(ref, target="main", call=self.refused)
                self.grant(ref)
        near = self.say(f"Yes. {words}")
        self.assertEqual(self.sources()[near], "request")
        self.assertIn("claude-sources", self.grant(near, call=self.refused))

    def test_only_a_person_typing_in_this_session_can_approve(self):
        words = f"Allow push on feature for goal {self.goal}"
        block = [{"type": "text", "text": words}]
        others = {
            # First, because a row after it would lose its link to the rows before.
            "subagent": self.say(words, isSidechain=True, parentUuid=None),
            "claude -p": self.say(words, origin=None, promptSource="sdk", turnOrigin="sdk", entrypoint="sdk-cli"),
            "another session": self.say(words, origin={"kind": "peer", "name": "cc-0f"}, isMeta=True, promptSource="system"),
            "background agent": self.say(words, origin={"kind": "task-notification"}, promptSource="system"),
            "schedule": self.say(words, origin=None, isMeta=True, turnOrigin="scheduled", promptSource="system"),
            "shell output": self.say(words, origin=None, promptSource=None, turnOrigin=None),
            "tool result": self.say([{"type": "tool_result", "content": words}], origin=None),
            "summary": self.say(words, isCompactSummary=True),
            "copied from another session": self.say(words, sessionId=str(uuid.uuid4())),
            "with an image": self.say([*block, {"type": "image"}]),
            "queued notification": self.queue(words, origin={"kind": "task-notification"}, commandMode="task-notification"),
            "queued without a person": self.queue(words, humanTurn=False),
            "unknown origin": self.say(words, origin="human"),
        }
        skill = self.say(f"<command-message>demo</command-message>\n<command-args>{words}</command-args>", promptSource=None)
        # The rows above chain to each other, so only their author can have left them out.
        typed = self.say(block)
        # A prompt whose author is unknown, or one with an image, is tracked but approves nothing.
        tracked = dict.fromkeys([skill, others["claude -p"], others["with an image"]], "request")
        self.assertEqual(self.sources(), {**tracked, typed: "grant"})
        for name, ref in others.items():
            with self.subTest(name):
                self.grant(ref, call=self.refused)
        self.grant(skill, call=self.refused)
        self.grant(typed)

    def test_rewinding_an_approval_withdraws_it(self):
        before = self.say("Hello")
        ref = self.say(f"Allow push on feature for goal {self.goal}")
        self.grant(ref)
        self.assertTrue(self.allowed())
        self.say("Something else", parentUuid=before)
        self.assertFalse(self.allowed())
        self.assertNotIn(ref, self.sources())

    def test_compaction_keeps_an_approval_and_an_ambiguous_row_does_not(self):
        ref = self.say(f"Allow push on feature for goal {self.goal}")
        self.grant(ref)
        self.add(type="system", subtype="compact_boundary", parentUuid=None, logicalParentUuid=ref)
        with self.file.open("a") as out:
            out.write('{"type": "assistant", "uuid": "half')  # Claude Code is still writing this row.
        self.assertTrue(self.allowed())
        self.rows.insert(1, {**self.rows[0], "message": {"role": "user", "content": "Different"}})
        self.save()
        self.assertFalse(self.allowed())

    def test_a_denial_holds_until_a_typed_revocation(self):
        self.grant(self.say(f"Allow push on feature for goal {self.goal}"))
        denied = self.grant(self.say(f"Deny push on feature for goal {self.goal}"), "push", "feature", "--deny")
        self.assertFalse(self.allowed())
        key = denied["grant"]["id"] if isinstance(denied.get("grant"), dict) else denied["receipt"]["id"]
        ref = self.say(f"Revoke {key} for goal {self.goal}")
        self.ok("grant", "--source-channel", "owner-direct", "--authenticated", "--revoke", key, "--source-ref", ref,
                "--principal", "local-user", *self.writer())
        self.assertTrue(self.allowed())

    def test_a_pause_holds_launches_until_the_person_resumes(self):
        early = f"Resume goal {self.goal}"
        too_soon = self.say(early)
        words = f"Pause goal {self.goal} until I have checked the budget"
        pause = self.queue(words)
        self.assertEqual(self.sources(), {too_soon: "request", pause: "pause"})
        self.control("pause", pause, words)
        self.assertIn("I have checked the budget", str(self.ok("next")["doNow"]))
        self.assertIn("paused", self.reserve(call=self.refused))
        self.control("resume", too_soon, early, "--pause-ref", pause, call=self.refused)
        resume = self.say(early)
        self.assertEqual(self.sources()[resume], "resume")
        self.control("resume", resume, early, "--pause-ref", pause)
        self.ok("reserve", "--task", "dates")
        self.assertFalse(self.ok("next").get("pause"))
        self.say("Not yet", parentUuid=pause)  # Rewinding the release restores the pause.
        self.assertEqual(self.ok("next")["pause"]["source"], pause)

    def test_a_pause_for_one_run_leaves_the_others_running(self):
        self.begin("two", self.goal)
        words = f"Pause goal {self.goal} run two until Monday"
        ref = self.say(words)
        self.control("pause", ref, words, scope="two")
        self.assertIn("paused", self.reserve(call=self.refused))
        self.use("one")
        self.reserve()
        missing = self.say(f"Pause goal {self.goal} run three until Monday")
        elsewhere = self.say("Pause goal other until Monday")
        vague = self.say(f"Pause goal {self.goal}")
        found = self.sources()
        self.assertEqual([found[ref] for ref in (missing, elsewhere, vague)], ["request"] * 3)

    def test_a_cancellation_is_recorded(self):
        words = f"Cancel goal {self.goal}"
        self.control("cancel", self.say(words), words)
        self.assertFalse(self.allowed())

    def test_another_session_or_a_missing_file_proves_nothing(self):
        ref = self.say(f"Allow push on feature for goal {self.goal}")
        self.env["CLAUDE_CODE_SESSION_ID"] = str(uuid.uuid4())
        self.grant(ref, call=self.refused)
        self.env["CLAUDE_CODE_SESSION_ID"] = SESSION
        copy = self.file.parent.parent / "-other" / self.file.name
        copy.parent.mkdir()
        copy.write_text(self.file.read_text())
        self.assertIn("one session file", self.grant(ref, call=self.refused))
        copy.unlink()
        self.grant(ref)
        self.file.unlink()
        self.assertFalse(self.allowed())


class ClaudeRequests(ClaudeSession):
    def setUp(self):
        super().setUp()
        self.say("Start the run")
        self.resume()
        self.route("status", *self.waiting())

    def resume(self):
        done = subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root, "--handle", SESSION],
                              env=self.env, capture_output=True, text=True, check=True)
        self.assertFalse(json.loads(done.stdout)["faults"])

    def waiting(self):
        return [i["id"] for i in self.ok("next")["intake"]]

    def route(self, disposition, request, *flags, call=None):
        return (call or self.ok)("route", "--role", "lead", "--request", request, "--reason", "Read the whole message",
                                 "--disposition", disposition, *flags, *self.writer())

    def attach(self, words):
        """Record a typed request as work and give it to the worker."""
        ref = self.say(words)
        key, = self.waiting()
        self.control("directive", ref, words)
        self.plan({**self.research, "request": key}, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        self.resume()
        self.route("attach", key, "--link", "dates")
        return ref, key

    def test_requests_show_up_without_a_resume_and_each_part_is_settled(self):
        self.queue("How far along are you? Also check the third source.")
        question, work = self.waiting()
        self.assertEqual(self.run_cli("stop-check").returncode, 1)
        self.route("status", question)
        self.assertEqual(self.waiting(), [work])
        self.route("hold", work)
        held, = self.ok("next")["intake"]
        self.assertEqual((held["id"], held["waiting"]), (work, "the recorded release condition"))

    def test_prompts_nobody_asked_for_stay_out(self):
        self.say("Report", origin={"kind": "task-notification"}, promptSource="system")
        self.say("Do this", origin={"kind": "peer"}, isMeta=True, promptSource="system")
        self.say("Stop the run", origin=None, isMeta=True, turnOrigin="scheduled", promptSource="system")
        self.say("<bash-input>ls</bash-input>", origin=None, promptSource=None, turnOrigin=None)
        self.say("Summary", isCompactSummary=True, origin=None, promptSource=None, turnOrigin=None)
        self.say([{"type": "tool_result", "content": "ok"}], origin=None, promptSource="sdk")
        self.assertEqual(self.waiting(), [])
        command = "<command-message>demo</command-message>\n<command-name>/demo</command-name>\n<command-args>One. Two.</command-args>"
        self.say(command, promptSource=None)
        self.assertEqual(len(self.waiting()), 1)

    def test_unverified_and_image_prompts_are_tracked_with_the_right_authority(self):
        self.say("Merge it", origin=None, promptSource="sdk", turnOrigin="sdk")
        item, = self.ok("next")["intake"]
        self.assertTrue(item["unverified"])
        self.route("lead", item["id"], "--lead-action", "merge", call=self.refused)
        self.route("hold", item["id"])
        words = "Match this picture"
        ref = self.say([{"type": "text", "text": words}, {"type": "image"}])
        self.say([{"type": "image"}])
        first, second = [i for i in self.ok("next")["intake"] if not i.get("waiting")]
        self.assertFalse(first["unverified"] or second["unverified"])
        self.control("directive", ref, words)

    def test_rewinding_takes_back_a_request_without_leaving_a_gap(self):
        before = self.say("Hello")
        self.say("Drop the second source")
        self.resume()
        hello, dropped = self.waiting()
        self.say("Keep both sources", parentUuid=before)
        kept = self.waiting()
        self.assertEqual((len(kept), kept[0]), (2, hello))
        self.assertNotIn(dropped, kept)
        self.route("status", dropped, call=self.refused)
        self.resume()
        self.assertFalse(self.ok("next")["intakeRanges"]["lead"].get("gap"))
        self.say("From the start", parentUuid=None)  # Even past the message where the list began.
        self.assertEqual(len(self.waiting()), 1)

    def test_a_message_missing_from_the_file_is_a_gap(self):
        ref = self.say("Check the third source")
        self.resume()
        self.rows = [r for r in self.rows if r["uuid"] != ref]
        self.save()
        self.assertTrue(self.ok("next")["intakeRanges"]["lead"]["gap"])
        self.assertIn("range:lead", self.waiting())
        self.file.unlink()
        self.assertIn("range:lead", self.waiting())

    def test_rewinding_past_assigned_work_stops_it_and_can_be_closed(self):
        ref, key = self.attach("Check the third source")
        event = self.ok("next")["directiveGaps"][0]["id"]
        resolve = ("resolve-directive", "--request", event, "--reason", "The owner took it back", "--rewound")
        self.refused(*resolve, *self.writer())
        self.ok("resolve-directive", "--request", event, "--reason", "The date check covers it", "--criterion", "R1", *self.writer())
        self.observe()
        self.ok("review-decisions", "--impact", "Check the third source", "--area", "R1", "research", "dates")
        self.assertEqual(self.quality("brief", "--task", "dates").returncode, 0)
        self.say("Never mind", parentUuid=self.rows[0]["uuid"])
        self.resume()
        self.observe()
        self.refused("reserve", "--task", "dates")
        self.assertIn("--rewound", self.ok("next")["directiveGaps"][0]["step"])
        self.ok(*resolve, *self.writer())
        self.assertEqual(self.ok("next")["directiveGaps"], [])
        self.rows.pop()  # The conversation is back where the request stands.
        self.save()
        self.assertEqual(len(self.ok("next")["directiveGaps"]), 1)

    def test_a_transferred_lead_starts_its_own_list(self):
        self.say("Unsettled request")
        lead = json.loads(next((self.workspace.parent / "leads").glob("*.json")).read_text())["id"]
        new = str(uuid.uuid4())
        self.resume()
        ref = self.say(f"Allow transfer on {lead} for goal {self.goal} to {new}")
        grant = self.grant(ref, "transfer", lead, "--recipient", new)["grant"]["id"]
        self.observe()
        checkpoint = self.ok("reconcile")["checkpoint"]
        done = self.run_cli("transfer", "--from", SESSION, "--checkpoint", checkpoint, "--grant", grant,
                            "--writer", new, "--seen", self.ok("next")["token"])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(json.loads(done.stdout)["unsettledRequests"]), 2)  # the request and the transfer message
        self.env["CLAUDE_CODE_SESSION_ID"] = new
        self.file = self.file.with_name(f"{new}.jsonl")
        self.rows = []
        self.say("Take over", sessionId=new)
        subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root, "--handle", new],
                       env=self.env, capture_output=True, check=True)
        view = self.ok("next", writer=new)
        self.assertFalse(view["intakeRanges"]["lead"].get("gap"))
        self.assertEqual([i["source"] for i in view["intake"]], [self.rows[0]["uuid"]])


class ReadableNoReader(ClaudeSession):
    """A run recorded with no reader, whose writer turns out to be a session the recorder can read."""
    harness = "Codex"

    def begin(self, slug, goal=None):
        self.discover("Codex")
        return super().begin(slug, goal)

    def ledger(self, *args):
        ledger = self.root / ".nthplusio-skills/decisions.json"
        return [subprocess.check_output([sys.executable, "-B", DECISIONS, *command, "--ledger", ledger],
                                        env=self.env, text=True).strip() for command in as_recorded(ledger, args)][0]

    def lead_resumes(self, handle):
        subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root, "--handle", handle],
                       env=self.env, capture_output=True, check=True)

    def assert_word_refused(self, writer):
        """Delivery on a bare receipt and a design ruling citing a reply the lead's session does not hold."""
        def call(command, *args, **kwargs):
            return (kwargs.get("call") or self.ok)(command, *args, "--writer", writer, "--seen",
                                                   self.ok("next", writer=writer)["token"], writer=writer)

        for question in ("Which time zone?", "Which calendar?"):
            self.ledger(*asked(question, blocks=["one/dates"]))
        self.ledger("render")
        gaps = self.ok("next", writer=writer)["decisionQueue"]["gaps"]
        call("review-decisions", "--impact", "Check the dates",
             *[word for gap in gaps for word in ("--area", gap, "research", "dates")])
        claim = call("claim-card", "--decision", "D1")["receipt"][0]["id"]
        with self.subTest("delivery"):
            call("reconcile-card", "--claim", claim, "--receipt", "made-up-link", call=self.refused)
        self.ledger("shown", "D2", "--where", "made-up-link")
        self.ledger("answer", "D2", "--ruling", "(a)", "--source", "owner", "--where", "made-up-reply")
        with self.subTest("design ruling"):
            call("link-ruling", "--decision", "D2", "--purpose", "design", "--source-ref", "made-up-reply",
                 "--principal", "local-user", call=self.refused)
        self.assertNotIn("rest on the lead's word", json.dumps(self.ok("next", writer=writer)))

    def test_the_writers_readable_session_ends_the_leads_word(self):
        self.say("Start the run")
        self.lead_resumes(SESSION)
        self.assert_word_refused(SESSION)
        del self.env["CLAUDE_CODE_SESSION_ID"]  # and it stays so when the session can no longer be read
        self.assertIs(self.state()["run"]["reader"], True)

    def test_a_transfer_run_by_the_old_lead_leaves_the_new_one_no_word_to_give(self):
        self.say("Start the run")
        lead = json.loads(next((self.workspace.parent / "leads").glob("*.json")).read_text())["id"]
        new = str(uuid.uuid4())
        self.lead_resumes(SESSION)
        ref = self.say(f"Allow transfer on {lead} for goal {self.goal} to {new}")
        grant = self.grant(ref, "transfer", lead, "--recipient", new)["grant"]["id"]
        self.observe()
        checkpoint = self.ok("reconcile")["checkpoint"]
        done = self.run_cli("transfer", "--from", SESSION, "--checkpoint", checkpoint, "--grant", grant,
                            "--writer", new, "--seen", self.ok("next")["token"])
        self.assertEqual(done.returncode, 0, done.stderr)
        self.env["CLAUDE_CODE_SESSION_ID"] = new  # before the new lead's reconcile --entry
        self.file = self.file.with_name(f"{new}.jsonl")
        self.rows = []
        self.say("Take over", sessionId=new)
        self.lead_resumes(new)
        self.assert_word_refused(new)


class ClaudeSavedFile(test_intake.SavedFile, ClaudeSession):
    host, lead, principal = "Claude Code", SESSION, "local-user"

    def ledger(self, *args):
        ledger = self.root / ".nthplusio-skills/decisions.json"
        for command in as_recorded(ledger, args):
            subprocess.run([sys.executable, "-B", DECISIONS, *command, "--ledger", ledger],
                           env=self.env, capture_output=True, check=True)

    def type(self, words):
        self.before = self.say("Hello")
        return self.say(words), self.rows[-1]["timestamp"]

    def withdraw(self):
        self.say("Something else", parentUuid=self.before)


class ClaudeCards(ClaudeSession):
    options = ("Use UTC", "Keep local time")

    def ledger(self, *args):
        ledger = self.root / ".nthplusio-skills/decisions.json"
        return [subprocess.check_output([sys.executable, "-B", DECISIONS, *command, "--ledger", ledger],
                                        env=self.env, text=True).strip() for command in as_recorded(ledger, args)][0]

    def ask(self, question="Which time zone?", options=options):
        """Record, claim and return the next card, without showing it."""
        self.ledger(*test_intake.ask_card(question, options))
        self.ledger("render")
        self.key = "D" + str(len(decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"]))
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.claim = self.ok("claim-card", "--decision", self.key, *self.writer())["receipt"][0]["id"]
        return self.ledger("card", self.key)

    def show(self, body, **fields):
        stop = fields.pop("stop", "end_turn")
        return self.add(type="assistant", message={"role": "assistant", "stop_reason": stop,
                                                   "content": [{"type": "text", "text": body}]}, **fields)

    def deliver(self, ref, call=None):
        return (call or self.ok)("reconcile-card", "--claim", self.claim, "--receipt", ref, *self.writer())

    def reply(self, ref, words, call=None, part="D1"):
        return (call or self.ok)("reply-card", "--part", part, "--source-ref", ref, "--principal", "local-user",
                                 "--text", words, *self.writer())

    def listed(self):
        done = subprocess.run([sys.executable, "-B", SCRIPT.with_name("intake.py"), "claude-sources", self.workspace],
                              env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Use UTC", done.stdout)
        return [(m["id"], m["kind"], m.get("choice")) for m in json.loads(done.stdout) if m["kind"] in ("card", "ruling")]

    def brief(self, *args, **kwargs):
        if args and args[0] == "D1":
            return self.quality("brief", "--task", "dates", "--decision", "D1")
        return super().brief(*args, **kwargs)

    def test_a_line_for_a_choice_made_without_asking_is_confirmed_like_a_card(self):
        self.ledger(*decided("Keep the newer date.", "Sources agree."))
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=["D1"])
        self.ok("sync", seen=False)
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.claim = self.ok("claim-card", "--decision", "D1", *self.writer())["receipt"][0]["id"]
        line = self.ledger("card", "D1")
        quoted = self.say(line)
        self.assertIn("not a message of the lead's", self.deliver(quoted, call=self.refused))
        ref = self.show(line)
        self.assertEqual(self.listed(), [(ref, "card", None)])
        self.assertEqual(self.deliver(ref)["receipt"]["state"], "delivered")
        entry = decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"][0]
        self.assertEqual(entry["shown"]["where"], ref)

    def test_a_typed_veto_of_a_shown_line_is_recorded(self):
        self.ledger(*decided("Keep the newer date.", "Sources agree."))
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=["D1"])
        self.ok("sync", seen=False)
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.claim = self.ok("claim-card", "--decision", "D1", *self.writer())["receipt"][0]["id"]
        self.deliver(self.show(self.ledger("card", "D1")))
        ref = self.say("veto D1")
        self.reply(ref, "veto D1")
        entry = decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"][0]
        self.assertEqual((entry["status"], entry["ruling"]["where"]), ("vetoed", ref))

    def claim_again(self):
        self.claim = self.ok("claim-card", "--decision", self.key, *self.writer())["receipt"][0]["id"]

    def owed(self):
        """What stop-check still asks the lead to do, as (action, subject)."""
        report = json.loads(self.run_cli("stop-check").stdout)
        return [(a["type"], a["subject"]) for a in report["refusals"]]

    def test_a_card_whose_only_display_is_refused_is_released_and_claimed_again(self):
        body = self.ask()
        linked = self.show("See <https://example.org/notes>\n\n" + body)
        self.assertIn("claim it again", self.deliver(linked, call=self.refused))
        self.assertNotIn(("reconcile", self.claim), self.owed())
        self.claim_again()
        self.assertEqual(self.deliver(self.show(body))["receipt"]["state"], "delivered")

    def test_a_card_never_sent_is_released_from_the_session_alone(self):
        self.say("Go on")
        body = self.ask()
        self.assertIn(("reconcile", self.claim), self.owed())
        self.assertEqual(self.deliver("absent")["receipt"]["state"], "absent")
        self.assertNotIn(("reconcile", self.claim), self.owed())
        self.claim_again()
        ref = self.show(body)
        self.assertIn(f"{ref} shows the card", self.deliver("absent", call=self.refused))
        self.assertEqual(self.deliver(ref)["receipt"]["state"], "delivered")

    def test_a_run_set_up_before_the_reader_was_recorded_keeps_its_claim(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        self.say("Go on")
        self.ask()
        path = self.workspace / "state.json"
        state = json.loads(path.read_text())
        state["run"].pop("reader", None)  # as the recorder wrote it before runs recorded this
        path.write_text(json.dumps(state))
        self.deliver("absent", call=self.refused)
        self.assertIn(("reconcile", self.claim), self.owed())

    def test_a_claim_on_a_replaced_question_blocks_nothing(self):
        self.ask()
        stale = self.claim
        self.key = revised(self.ledger, "replace", "D1", now="A third source turned up.")
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.assertNotIn(("reconcile", stale), self.owed())
        self.claim_again()

    def test_a_recorded_reply_and_a_linked_ruling_hold_the_turn_until_followed_up(self):
        self.deliver(self.show(self.ask()))
        ref = self.say("D1b")
        self.reply(ref, "D1b")
        self.assertIn(("ruling-follow-up", "D1"), self.owed())
        self.ledger("consequence", "D1", "--kind", "none", "--what", "The planned task covers it")
        self.assertNotIn(("ruling-follow-up", "D1"), self.owed())
        self.deliver(self.show(self.ask("Which calendar?", ("Solar", "Lunar"))))
        ref = self.say("D2a")
        entry = decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"][1]
        self.ledger("answer", "D2", "--ruling", "D2a", "--source", "owner", "--where", ref,
                    "--at", self.rows[-1]["timestamp"])
        self.assertNotIn(("ruling-follow-up", "D2"), self.owed())
        self.ok("link-ruling", "--decision", "D2", "--purpose", "design", "--source-ref", ref, "--principal",
                "local-user", "--part", "D2", *self.writer())
        self.assertIn(("ruling-follow-up", "D2"), self.owed())
        self.assertIn("Which calendar? Holds: ", self.quality("brief", "--task", "dates", "--decision", "D2").stdout)

    def test_an_answer_to_a_shown_card_releases_its_task_until_it_is_rewound(self):
        card = self.show(self.ask(), stop="tool_use")
        self.add(type="assistant", message={"role": "assistant", "stop_reason": "tool_use",
                                            "content": [{"type": "tool_use", "name": "Bash", "input": {}}]})
        self.say([{"type": "tool_result", "content": "ok"}], origin=None)
        self.deliver(card)
        ref = self.queue("D1b")
        self.assertEqual(self.listed(), [(card, "card", None), (ref, "ruling", "b")])
        self.reply(ref, "D1a", call=self.refused)
        self.reply(ref, "D1b")
        entry = decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"][0]
        self.assertEqual((entry["status"], entry["ruling"]["text"], entry["ruling"]["where"]), ("answered", "D1b", ref))
        self.add(type="system", subtype="compact_boundary", parentUuid=None, logicalParentUuid=ref)
        subprocess.run([sys.executable, "-B", str(SCRIPT), "resume", "--root", self.root, "--handle", SESSION],
                       env=self.env, capture_output=True, check=True)
        self.observe()
        self.ok("review-decisions", "--impact", "Check dates against the ruling", "--area", "R1", "research", "dates")
        done = self.brief("D1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.say("Wait", parentUuid=card)
        self.refused("reserve", "--task", "dates")
        self.rows.pop()
        self.save()
        self.ok("reserve", "--task", "dates")

    def test_an_earlier_answer_without_a_letter_can_be_confirmed(self):
        keep_version_7(self.root / ".nthplusio-skills/decisions.json")
        def confirm():
            return subprocess.run([sys.executable, "-B", SCRIPT.with_name("intake.py"), "confirm", self.workspace, "D1"],
                                  env=self.env, capture_output=True, text=True)

        def link(ref, call):
            return call("link-ruling", "--decision", "D1", "--part", "D1", "--purpose", "design", "--source-ref", ref,
                        "--principal", "local-user", *self.writer())

        self.ledger(*test_intake.ask_card("Which time zone?", ("Use UTC", "Keep local time")))
        self.ledger("render")
        card = self.show(self.ledger("card", "D1"))
        self.ledger("shown", "D1", "--where", card, "--at", self.rows[-1]["timestamp"])
        answer = self.say("Go with UTC please")
        self.ledger("answer", "D1", "--ruling", "Go with UTC please", "--source", "owner", "--where", answer,
                    "--at", self.rows[-1]["timestamp"])
        link(answer, self.refused)
        self.assertIn("intake.py confirm", link(self.say("Confirm D1a"), self.refused))
        prompt = confirm()
        self.assertEqual(prompt.returncode, 0, prompt.stderr)
        self.assertIn('Earlier answer: "Go with UTC please"', prompt.stdout)
        self.show(prompt.stdout.strip())
        link(self.say("Confirm D1a"), self.ok)
        self.env["CLAUDE_CODE_SESSION_ID"] = str(uuid.uuid4())
        self.assertIn("the active lead's own conversation", confirm().stderr)

    def test_only_a_person_answering_the_card_on_screen_counts(self):
        body = self.ask()
        early = self.say("D1a")
        self.reply(early, "D1a", call=self.refused)
        card = self.show(body)
        self.deliver(card)
        behind = self.rows[-1]["timestamp"]
        self.rows[-1]["timestamp"] = datetime.now(timezone.utc).isoformat()
        refused = {
            "typed before the card, delivered after it": self.queue("D1a"),
            "claude -p": self.say("D1a", origin=None, promptSource="sdk", turnOrigin="sdk"),
            "another session": self.say("D1a", origin={"kind": "peer"}, isMeta=True),
            "no choice": self.say("Sounds good"),
            "accepts without numbers": self.say("All recommended"),
            "qualified": self.say("D1a but only for reports"),
            "no such option": self.say("D1c"),
        }
        self.rows[[r["uuid"] for r in self.rows].index(refused["typed before the card, delivered after it"])]["timestamp"] = behind
        self.save()
        words = {r["uuid"]: r.get("attachment", {}).get("prompt") or r["message"]["content"] for r in self.rows}
        for name, ref in refused.items():
            with self.subTest(name):
                self.reply(ref, words[ref], call=self.refused)
        self.assertEqual(self.listed(), [(card, "card", None)])
        self.reply(self.say("1 a."), "1 a.")

    def test_a_card_the_person_may_not_have_seen_as_written_is_not_delivered(self):
        body = self.ask()
        for name, change in {
            "cut off": {"stop": "max_tokens"}, "interrupted": {"stop": None}, "API error": {"isApiErrorMessage": True},
            "subagent": {"isSidechain": True, "parentUuid": None}, "another session": {"sessionId": str(uuid.uuid4())},
        }.items():
            with self.subTest(name):
                self.rows = []
                self.deliver(self.show(body, **change), call=self.refused)
        with self.subTest("options swapped"):
            self.rows = []
            swapped = body.replace("Use UTC", "X").replace("Keep local time", "Use UTC").replace("X", "Keep local time")
            self.deliver(self.show(swapped), call=self.refused)
        self.rows = []
        self.deliver(self.show(body))

    def test_a_later_conflicting_wording_cannot_be_answered(self):
        body = self.ask()
        self.deliver(self.show(body))
        self.show(body.replace("Keep local time", "Drop the time"))
        self.reply(self.say("D1b"), "D1b", call=self.refused)

    def test_a_launch_limit_needs_the_whole_option(self):
        limit = f"Limit goal {self.goal} to 0 worker starts."
        release = f"Remove the worker start limit for goal {self.goal}."
        self.deliver(self.show(self.ask(f"Worker start limit for goal {self.goal}?", (limit, release))))
        self.reply(self.say("D1a"), "D1a", call=self.refused)
        self.reply(self.say("D1a. " + limit), "D1a. " + limit)
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)

    def test_a_requirement_card_changes_only_its_own_words_once(self):
        old, new = "Do not invent a date", "Cite both sources"
        body = self.ask(f"Change requirement R1 in run one for goal {self.goal}?", (f"Change to: {new}", f"Keep: {old}"))
        self.deliver(self.show(body))
        self.reply(self.say("D1a"), "D1a")
        amend = ("amend", "--decision", "D1", "--criterion", "R1")
        for flags in (("--text", "Cite one source"), ("--retire",)):
            self.assertIn(new, self.quality(*amend, *flags).stderr)
        done = self.quality(*amend, "--text", new)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("already made its change", self.quality(*amend, "--text", new).stderr)
        self.ledger(*asked("Change requirement R1?", (f"Change to: {old}", f"Keep: {new}"), because="It fits.",
                           why="Sources differ", now="Unsettled", blocks=["one/dates"]))
        self.ledger("render")
        self.assertIn("run <workspace>", self.refused("claim-card", "--decision", "D2", *self.writer()))

    def test_a_card_can_ask_for_one_exact_command(self):
        words = f"Allow push on feature for goal {self.goal} run one"
        self.ledger(*action("Allow the push?", f"Send `{words}`.", because="Allow it", why="The branch is ready",
                            now="Not pushed", if_wait="It stays local", blocks=["one/dates"]))
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.claim = self.ok("claim-card", "--decision", "D1", *self.writer())["receipt"][0]["id"]
        self.deliver(self.show(self.ledger("card", "D1")))
        ref = self.say(words)
        self.reply(ref, words, call=self.refused)
        self.grant(ref)
        self.reply(ref, words)

    def test_done_answers_a_card_of_steps(self):
        self.ledger(*action("Can the check read the branch?", "Grant read access", because="Grant access",
                            why="The check needs it", now="Refused", blocks=["one/dates"]))
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        claim = self.ok("claim-card", "--decision", "D1", *self.writer())["receipt"][0]
        self.claim = claim["id"]
        self.assertEqual(claim["replies"], ["D1 done"])
        self.deliver(self.show(self.ledger("card", "D1")))
        self.reply(self.say("D1 done but check it"), "D1 done but check it", call=self.refused)
        self.reply(self.say("D1 done"), "D1 done")


if __name__ == "__main__":
    unittest.main()
