"""Public recorder replays. The private adapter file is separate from the writer's commands and relays."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from itertools import count, product
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import test_acceptance
from test_acceptance import GoalRuns
import test_run
from test_run import SCRIPT, action, ago, asked, choices, filed, revised


def ask_card(question, options, *, why="Dates differ", now="Unsettled", block="one/dates"):
    """The arguments that save an ask recommending its first option. An upgrade test writes with an older
    decisions.py, which takes add and its flags in place of a form, with the recommendation as free text."""
    if "def cmd_add(" not in Path(test_run.DECISIONS).read_text():
        return asked(question, options, because="It fits.", why=why, now=now, blocks=[block])
    return ("add", "--question", question, "--recommendation", options[0], "--why", why, "--now", now,
            *(arg for option in options for arg in ("--option", option)), "--block", block)


class AmpFixture(GoalRuns):
    def setUp(self):
        super().setUp()
        self.env.pop("ORCHESTRATE_OBSERVATIONS")
        private = Path(self.briefs.name)
        self.export = private / "export.json"
        amp = private / "amp"
        amp.write_text('#!/bin/sh\n[ "$*" = "threads export lead" ] || exit 2\necho 1 >> "$EXPORT.calls"\ncat "$EXPORT"\n')
        amp.chmod(0o700)
        self.env.update(AMP_CURRENT_THREAD_ID="lead", AMP_USER_ID="owner", EXPORT=str(self.export),
                        PATH=str(private) + os.pathsep + self.env["PATH"])
        self.goal = self.begin("one")["goal"]
        self.message = {"protocolMessageID": "M-original", "protocolMessageVersion": 0, "role": "user",
                        "createdAt": ago(0), "meta": {"fromWebOrApp": True, "fromUserID": "owner"},
                        "content": [{"type": "text", "text": f"Allow push on feature for goal {self.goal} run one"}]}
        self.grant = ("grant", "--action", "push", "--target", "feature", "--principal", "owner",
                      "--source-ref", "M-original")
        self.direct = ("--source-channel", "owner-direct", "--authenticated")

    def publish(self, *messages, **fields):
        self.export.write_text(json.dumps({"id": "lead", "creatorUserID": "owner", "messages": messages, **fields}))

    def calls(self):
        return len(Path(str(self.export) + ".calls").read_text().splitlines())


class SavedFile:
    """A saved observation file beside a lead conversation the recorder can read. Every such host runs these tests."""

    def save_file(self, host, words, at, conversation, source="M-saved", **permission):
        lead = json.loads(next((self.workspace.parent / "leads").glob("*.json")).read_text())
        self.host_file.write_text(json.dumps({
            "host": host, "lead": lead["id"], "lineage": lead["lineage"], "ownershipRevision": 1,
            "owners": {self.goal: [self.principal]}, "messages": [{
                "conversation": conversation, "id": source, "author": self.principal, "revision": "0", "at": at,
                "observedAt": ago(0), "text": words, "parts": {"1": {"goal": self.goal, "scope": "goal", **permission}}}]}))
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)

    def approve(self, source):
        return self.run_cli("grant", "--source-channel", "owner-direct", "--authenticated", "--action", "push", "--target",
                            "feature", "--source-ref", source, "--principal", self.principal, *self.writer())

    def decided(self, words, at):
        self.ledger("import", "--kind", "ask", "--question", "Which source wins?", "--ruling", words, "--where", "M-saved", "--at", at)

    def link(self, purpose):
        return self.run_cli("link-ruling", "--decision", "D1", "--purpose", purpose, "--conversation", "planner",
                            "--source-ref", "M-saved", "--principal", self.principal, *self.writer())

    def test_a_saved_file_cannot_supply_or_restore_an_approval(self):
        words = f"Allow push on feature for goal {self.goal}"
        source, at = self.type(words)
        for host in (self.host, self.host.lower(), "another host"):
            with self.subTest(host=host):
                grant = {"kind": "grant", "action": "push", "target": "feature", "effect": "allow"}
                self.save_file(host, words, at, self.lead, source, **grant)
                self.assertEqual(self.approve(source).returncode, 0)
                self.withdraw()
                self.assertEqual(self.approve(source).returncode, 1)
                self.assertEqual(self.run_cli("effect", "--intend", "push", "--target", "feature", *self.writer()).returncode, 1)
                for conversation in (self.lead, "planner"):
                    self.save_file(host, words, at, conversation, **grant)
                    self.assertEqual(self.approve("M-saved").returncode, 1)
                source, at = self.type(words)

    def test_a_saved_label_cannot_turn_a_lead_message_into_a_release(self):
        words = f"Pause goal {self.goal} until Monday"
        pause, _ = self.type(words)
        self.ok("record", "--kind", "pause", "--scope", "goal", "--principal", self.principal, "--source-ref", pause,
                "--text", words, *self.writer())
        source, at = self.type("Hello there")
        self.save_file(self.host, "Hello there", at, self.lead, source, kind="resume", pauseRef=pause)
        self.refused("record", "--kind", "resume", "--scope", "goal", "--principal", self.principal, "--source-ref", source,
                     "--pause-ref", pause, "--text", "Hello there", *self.writer())

    def test_a_saved_file_supplies_another_conversation_but_never_a_launch_limit(self):
        self.type("Hello")
        at = ago(0)
        self.decided("The newer one", at)
        self.save_file(self.host, "The newer one", at, "planner", kind="ruling", purpose="budget", ceiling=None)
        self.assertIn("offer the exact option as a ready-made reply", self.link("budget").stderr)
        self.save_file(self.host, "The newer one", at, "planner", kind="ruling", purpose="design")
        done = self.link("design")
        self.assertEqual(done.returncode, 0, done.stderr)


class AmpSavedFile(SavedFile, AmpFixture):
    host, lead, principal = "Amp", "lead", "owner"

    def ledger(self, *args):
        test_run.keep_version_7(args, self.root / ".nthplusio-skills/decisions.json")
        subprocess.run([sys.executable, "-B", test_run.DECISIONS, *args, "--ledger",
                        self.root / ".nthplusio-skills/decisions.json"], env=self.env, capture_output=True, check=True)

    def type(self, words):
        self.sent = getattr(self, "sent", 0) + 1
        message = {**self.message, "protocolMessageID": f"M-{self.sent}", "createdAt": ago(0),
                   "content": [{"type": "text", "text": words}]}
        self.publish(message)
        return message["protocolMessageID"], message["createdAt"]

    def withdraw(self):
        self.publish()


class RequestFixture(AmpFixture):
    speed = "Cut verification time by 80% without any loss of validation or proof of verification"

    def owner(self, words, **fields):
        return {**self.message, "content": [{"type": "text", "text": words}], **fields}

    def query(self, state, *flags, handle="lead"):
        done = subprocess.run([sys.executable, "-B", SCRIPT.with_name("intake.py"), "pending", "--root", self.root,
                               "--handle", handle, *flags], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, {"pending": 1, "unknown": 2}.get(state, 0), done.stdout + done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual(result["state"], state)
        self.assertNotIn(self.speed, done.stdout)
        return result

    def replay(self):
        self.publish(self.owner(self.speed))
        self.enter()
        before = self.ok("next")
        self.assertNotIn("speed", [t["name"] for t in self.state()["tasks"]])
        keys = [a["subject"] for a in before["actions"] if a["type"] == "intake"]
        self.assertEqual(len(keys), 1)
        self.assertIn("M-original", str(before["doNow"]))
        stop = self.run_cli("stop-check")
        self.assertEqual(stop.returncode, 1, stop.stderr)
        self.assertEqual([a["subject"] for a in json.loads(stop.stdout)["refusals"] if a["type"] == "intake"], keys)
        self.assertEqual(self.query("pending", "--message-id", "M-original")["requests"], keys)
        self.enter()
        self.enter()
        self.assertEqual([i["id"] for i in self.ok("next")["intake"]], keys)
        self.assertEqual(self.query("pending", "--recorded", "--message-id", "M-original")["requests"], keys)
        return keys[0]


class CardFixture(RequestFixture):
    source = ("--source-ref", "M-original", "--principal", "owner")

    def launch_options(self, limit=0, goal=None):
        goal = goal or self.goal
        starts = "start" if limit == 1 else "starts"
        return f"Limit goal {goal} to {limit} worker {starts}.", f"Remove the worker start limit for goal {goal}."

    def ledger(self, *args):
        test_run.keep_version_7(args, self.root / ".nthplusio-skills/decisions.json")
        return subprocess.check_output([sys.executable, "-B", test_run.DECISIONS, *args, "--ledger",
                                        self.root / ".nthplusio-skills/decisions.json"], env=self.env, text=True).strip()

    def show(self, key="D1", options=("Use UTC", "Keep local time"), *, at=None, question="Which time zone?",
             claim=False, block="one/dates"):
        self.ledger(*ask_card(question, options, block=block))
        return self.present(key, at=at, claim=claim)

    def present(self, key, *, at=None, claim=False):
        """The lead's message that shows a written card, claimed first or marked as shown."""
        self.ledger("render")
        if claim:
            self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
            self.claim = self.ok("claim-card", "--decision", key, *self.writer())["receipt"][0]["id"]
        card = self.ledger("card", key)
        at = at or ago(0)
        if not claim:
            self.ledger("shown", key, "--where", "lead", "--at", at)
        return {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": "card-" + key, "protocolMessageVersion": 1,
                "createdAt": at, "content": [{"type": "thinking"}, {"type": "text", "text": card}, {"type": "tool_use"}]}

    def answer(self, words, **fields):
        pointer = ("You lead orchestrated work as lead, with 1 run(s) on open goals. Before anything else run "
                   "`python3 -B /skill/scripts/run.py resume --root /repo --handle lead --hook Amp`: it restores "
                   "your role, goals, obligations and next step. Read /skill/SKILL.md if you no longer hold the skill's text.")
        return {"role": "user", "protocolMessageID": "M-original",
                "meta": {"fromUserID": "owner", "sentAt": 123, "fromDeviceID": "d"},
                "protocolMessageVersion": 1, "createdAt": datetime.now(timezone.utc).isoformat(),
                "content": [{"type": "text", "text": words},
                {"type": "text", "text": pointer, "hidden": True}], **fields}

    def offer(self, card, *lines):
        message = deepcopy(card)
        block = message["content"][1]
        block["text"] = "\n".join(["Status update.", "", block["text"], "", "One question open.", "",
                                   "<suggested-replies>", *lines, "</suggested-replies>"])
        return message

    def record_answer(self, words, key="D1", **kwargs):
        self.ledger("answer", key, "--source", "owner", "--where", kwargs.get("where", "lead"), "--ruling", words,
                    "--at", kwargs.get("at", ago(0)))

    def link(self, key="D1", purpose="design", reject=False):
        return (self.refused if reject else self.ok)("link-ruling", "--decision", key, "--purpose", purpose, "--part", key,
                                                     *self.source, *self.writer())

    def reserve_dates(self):
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded the owner's answer", *self.writer())
        self.observe()
        self.ok("review-decisions", "--impact", "Check dates against the ruling", "--area", "R1", "research", "dates")
        brief = self.quality("brief", "--task", "dates", "--decision", "D1")
        self.assertEqual(brief.returncode, 0, brief.stderr)
        return self.ok("reserve", "--task", "dates")

    def lookup(self, command="amp-sources", *keys):
        return subprocess.run([sys.executable, "-B", SCRIPT.with_name("intake.py"), command, self.workspace, *keys],
                              env=self.env, capture_output=True, text=True)


class ReusedInterpreter(CardFixture):
    def invoke(self, *argv, error=""):
        before = self.calls()
        with (patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]), patch.dict(os.environ, self.env, clear=True),
              redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO())):
            import quality
            import run

            main = quality.main if argv[0] == "brief" else run.main
            result = main(list(map(str, argv)))
        self.assertEqual((result, err.getvalue()), (int(bool(error)), error))
        self.assertEqual(self.calls() - before, 1)

    def test_member_views_share_one_export_but_an_edited_grant_cannot_survive(self):
        self.publish(self.message)
        self.begin("two", self.goal)
        self.use("one")
        self.enter()
        self.invoke("resume", "--root", self.root, "--handle", "lead")
        self.publish({**self.message, "editedAt": ago(0), "protocolMessageVersion": 1})
        command, *args = (*self.grant, *self.direct, *self.writer())
        self.invoke(command, self.workspace, *args, error=self.refused(command, *args))

    def test_a_failed_export_is_not_repeated_for_each_grant(self):
        second = {**self.message, "protocolMessageID": "M-second",
                  "content": [{"type": "text", "text": f"Allow push on release for goal {self.goal} run one"}]}
        self.publish(self.message, second)
        self.ok(*self.grant, *self.direct, *self.writer())
        self.ok("grant", "--action", "push", "--target", "release", "--principal", "owner", "--source-ref", "M-second",
                *self.direct, *self.writer())
        self.publish(self.message, second, truncated=True)
        self.invoke("reconcile", self.workspace)

    def test_edited_release_cannot_remove_zero_after_resume(self):
        zero, release = self.launch_options()
        question = f"Worker start limit for goal {self.goal}?"
        first = self.show(options=(zero, release), question=question)
        answer = self.answer("D1a. " + zero)
        self.publish(first, answer)
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a. " + zero, *self.writer())
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        second = self.show("D2", (zero, release), question=question)
        reply = self.answer("D2b. " + release, protocolMessageID="second")
        self.publish(first, answer, second, reply)
        self.invoke("resume", "--root", self.root, "--handle", "lead")
        reply["content"][0]["text"] = "D2a. " + zero
        reply.update(editedAt=ago(0), protocolMessageVersion=2)
        self.publish(first, answer, second, reply)
        args = ("--source-ref", "second", "--principal", "owner", "--text", "D2b. " + release, *self.writer())
        self.invoke("reply-card", self.workspace, *args, error=self.refused("reply-card", *args))
        self.refused("budget", "--decision", "D2", "--unlimited", *self.writer())
        self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)
        self.refused("reserve", "--task", "dates")

    def test_edited_design_cannot_link_brief_or_reserve(self):
        card, reply = self.show(), self.answer("D1a")
        self.publish(card, reply)
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded the answer", *self.writer())
        self.observe()
        self.ok("review-decisions", "--impact", "Check dates", "--area", "R1", "research", "dates")
        args = ("--task", "dates", "--decision", "D1")
        self.invoke("brief", self.workspace, *args, *self.writer())
        reply["content"][0]["text"] = "D1b"
        reply.update(editedAt=ago(0), protocolMessageVersion=2)
        self.publish(card, reply)
        with self.subTest(command="brief"):
            fresh = self.quality("brief", *args)
            self.assertEqual(fresh.returncode, 1)
            self.invoke("brief", self.workspace, *args, *self.writer(), error=fresh.stderr)
        with self.subTest(command="link-ruling"):
            self.invoke("link-ruling", self.workspace, "--decision", "D1", "--purpose", "design", "--part", "D1",
                        *self.source, *self.writer(), error=self.link(reject=True))
        with self.subTest(command="reserve"):
            self.invoke("reserve", self.workspace, "--task", "dates", *self.writer(),
                        error=self.refused("reserve", "--task", "dates"))


class AmpCardReplies(CardFixture):
    def rulings(self, *messages):
        self.publish(*messages)
        result = self.lookup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Use UTC", result.stdout)
        return {p["part"]: p["choice"] for p in json.loads(result.stdout) if p["kind"] == "ruling"}

    def test_a_card_is_answered_by_every_letter_it_has_and_by_no_other(self):
        for key, count in (("D1", 5), ("D2", 12)):
            options = [f"Wait {n} h. Then retry." for n in range(1, count + 1)]
            last, past = chr(96 + count), chr(97 + count)
            card = self.show(key, options, question=f"Which wait for {key}?")
            with self.subTest(count=count):
                for words in (f"{key}{last}", f"{key[1:]} {last.upper()}."):
                    self.assertEqual(self.rulings(card, self.answer(words)), {key: last})
                self.assertEqual(self.rulings(card, self.answer(f"{key}{past}")), {})
                named = self.offer(card, f"**{key}{last}**", f"**{key}{past}**")
                self.assertEqual(self.rulings(named, self.answer(f"{key}{last}")), {key: last})
                self.assertEqual(self.rulings(named, self.answer(f"{key}{past}")), {})
                # The quoted option's own "12 h" is not a second choice.
                quoted = f"{key}{last}. {options[-1]}"
                offered = self.offer(card, f"**{key}{last}.** {options[-1]}")
                self.assertEqual(self.rulings(offered, self.answer(quoted)), {key: last})
        self.publish(card, self.answer("D2l"))
        self.enter()
        self.refused("reply-card", *self.source, "--text", "D2m", *self.writer())
        receipt = self.ok("reply-card", *self.source, "--text", "D2l", *self.writer())
        self.assertIn('"choice": "l"', json.dumps(receipt))

    def test_generated_last_display_per_decision(self):
        cards = {"D1": self.show(), "D2": self.show("D2", question="Which second date?")}
        rng = random.Random(47)
        variants = ["changed", "hidden", "edited", "truncated", "cancelled", "missing-id", "bad-time",
                    "missing-block", "relay", "html", "loose", "cut", "double", "code", "strike", "front-matter",
                    "incomplete", "no-type", "unbalanced", "unclosed-image", "inline-options", "no-separator"]
        mentions = ["Decisions: 1 open, 1 blocking ({} blocks dates).", "{} is still open.", "**{} is open.**",
                    "[{}](https://example.org/notes)", "[{}. Notes](notes)", "> {}a", "> {}: (a)",
                    "- **{}:** Still waiting.", "Refer to **{}** for the dates."]
        events = [(key, kind) for key in cards for kind in variants + mentions]
        rng.shuffle(events)
        for key, kind in events:
            # Each export starts with unused numbers. A conflict survives even a correct reprint.
            messages, latest, expected = [], {}, {}
            conflicts = set()
            other = "D1" if key == "D2" else "D2"
            for decision, event in ((key, "show"), (other, "show"), (key, kind), (other, "changed"), (key, "show")):
                card = deepcopy(cards[decision])
                ref = f"card-{len(messages)}"
                card.update(protocolMessageID=ref, createdAt=datetime.now(timezone.utc).isoformat())
                card["content"].append({"type": "text", "text": f"<suggested-replies>\n{decision}a. Use UTC\n</suggested-replies>"})
                block = card["content"][1]
                body = block["text"]
                if event in ("hidden", "edited", "truncated"):
                    card[event] = True
                elif event == "cancelled":
                    card["state"]["stopReason"] = "cancelled"
                elif event == "missing-id":
                    del card["protocolMessageID"]
                elif event == "bad-time":
                    card["createdAt"] = "missing"
                elif event == "missing-block":
                    card["content"].append(None)
                elif event == "no-type":
                    del block["type"]
                elif event == "incomplete":
                    card["state"]["type"] = "streaming"
                elif event == "relay":
                    card["meta"] = {"fromExecutorThreadID": "child"}
                elif event in mentions:
                    card["content"] = [{"type": "text", "text": event.format(decision)}]
                elif event != "show":
                    block["text"] = {
                        "changed": body.replace("Use UTC", "Keep local time"), "html": f"<!--\n{body}\n-->",
                        "loose": body.replace("**" + decision + ". ", "### " + decision.lower() + ": "),
                        "no-separator": body.replace(decision + ".", decision),
                        "inline-options": f"**{decision} (a) Keep local time or (b) Use UTC**",
                        "cut": " **" + decision, "double": body + "\n\n> " + body,
                        "code": "```\n" + body, "strike": "~~Wait\n" + body + "\nnow~~", "front-matter": "---\n" + body,
                        "unbalanced": "[Time](clock((UTC))\n" + body, "unclosed-image": "![Map](name(2)\n" + body,
                    }[event]
                messages.append(card)
                if event in ("changed", "inline-options"):
                    conflicts.add(decision)
                if event not in mentions:
                    latest[decision] = ref if event == "show" and decision not in conflicts else None
                for target in cards:
                    source = f"answer-{len(messages)}-{target}"
                    words = target + rng.choice(("a", "a. Use UTC"))
                    messages.append(self.answer(words, protocolMessageID=source))
                    if latest.get(target):
                        expected[source] = (target, latest[target])
            self.publish(*messages)
            result = self.lookup()
            self.assertEqual(result.returncode, 0, result.stderr)
            actual = {r["id"]: (r["part"], r["shownIn"]) for r in json.loads(result.stdout) if r["kind"] == "ruling"}
            self.assertEqual(actual, expected, kind)

    def test_formatted_fields_never_revive_an_earlier_design_card(self):
        card = self.show()
        title, _, fields = card["content"][1]["text"].partition("\n")
        title = title.strip("*")
        fields = fields.replace("Use UTC", "TEMP").replace("Keep local time", "Use UTC").replace("TEMP", "Keep local time")
        rng = random.Random(90)

        def wrap(label):
            for _ in range(rng.randint(1, 5)):
                label = rng.choice(("**{}**", "_{}_", "***{}***", "[{}](notes_(one))", "### {}")).format(label)
            return label

        swaps = [pattern.format(title) + "\n" + fields for pattern in
                 ("**[{}](url)**", "### [{}](url)", "***__{}__***", "__*[{}](url)*__", "[**{}**](url)")]
        swaps.extend(["[D1][notes]. Which time zone?\n" + fields + "\n[notes]: url",
                      "[D](url)**1**. Which time zone?\nConsulting support. The decision remains open.\n" + fields])
        for _ in range(128):
            changed = fields
            for label in ("Recommendation", "Why it's asked", "Now", "Options", "Holding up"):
                changed = changed.replace(f"**{label}:**", wrap(label + ":"))
            heading = rng.choice((title, title.replace("D1.", "D1"), title.replace("D1", wrap("D1"))))
            swaps.append(wrap(heading) + "\n" + changed)
        mentions = ["Decisions: 1 open, 1 blocking (D1 blocks dates).", "D1 is open.", "[D1. Notes](notes)",
                    "- **D1:** Still waiting.", "Card D1: (a) local or (b) UTC?"]
        for i, body in enumerate(swaps + mentions):
            original = {**card, "protocolMessageID": f"original-{i}"}
            repeat = {**card, "protocolMessageID": f"repeat-{i}", "content": [{"type": "text", "text": body}]}
            reply = self.answer("D1a", protocolMessageID=f"answer-{i}")
            self.publish(original, repeat, reply)
            result = self.lookup()
            self.assertEqual(result.returncode, 0, result.stderr)
            expected = {f"answer-{i}": f"original-{i}"} if body in mentions else {}
            self.assertEqual({r["id"]: r["shownIn"] for r in json.loads(result.stdout) if r["kind"] == "ruling"}, expected)

    def test_owner_only_version_zero_reply_selects_just_the_named_card(self):
        first, second = self.show(), self.show("D2", question="Which second date?")
        self.assertFalse(self.rulings(first, second, self.answer("D1b", meta={"fromUserID": "owner"})))
        reply = self.owner("D1b", meta={"fromUserID": "owner"}, createdAt=datetime.now(timezone.utc).isoformat())
        self.assertEqual(self.rulings(first, second, reply), {"D1": "b"})
        self.enter()
        self.refused("reply-card", *self.source, "--part", "D2", "--text", "D1b", *self.writer())
        self.ok("reply-card", *self.source, "--part", "D1", "--text", "D1b", *self.writer())

    def test_confirmation_uses_history_before_the_prompt(self):
        card = self.show()
        self.record_answer("Use UTC")
        self.publish(card)
        result = self.lookup("confirm", "D1")
        self.assertEqual(result.returncode, 0, result.stderr)
        prompt = {**card, "protocolMessageID": "prompt", "createdAt": ago(0),
                  "content": [{"type": "text", "text": result.stdout.strip()}]}
        answer = self.answer("Confirm D1a")
        for bad in ({**card, "hidden": True}, {**card, "content": [{"type": "text", "text": "**D1. Changed**"}]}):
            repeat = {**bad, "protocolMessageID": "repeat"}
            self.publish(card, repeat)
            self.assertNotEqual(self.lookup("confirm", "D1").returncode, 0)
            self.assertFalse(self.rulings(card, repeat, prompt, answer))
            self.assertFalse(self.rulings(card, prompt, repeat, answer))
            self.assertEqual(self.rulings(card, prompt, answer, repeat), {"D1": "a"})
            self.assertFalse(self.rulings(card, {**prompt, "hidden": True}, self.answer("D1a")))

    def test_whole_numbered_replies(self):
        one = self.show()
        self.assertFalse(self.rulings(one, self.answer("b")))
        two = self.show("D2", question="Which second date?")
        many = {"D1": "a", "D2": "b"}
        for words, picks in (("D1a", {"D1": "a"}), ("1 b", {"D1": "b"}), ("D1: (a), D2: b", many),
                             ("1a 2b", many), ("1 a. 2 b.", many), ("D1a and 2b", many), ("1a\n2b", many),
                             ("1 and D2 both b", {"D1": "b", "D2": "b"}), ("ALL  RECOMMENDED.", {}),
                             ("b", {}), ("D1a, D1b", {}), ("1a 2c", {}), ("D1a only if free", {}),
                             ("1a and 2b then publish", {}), ('"1a"', {}), ("> 1a", {}), ("`1a`", {})):
            with self.subTest(words=words):
                self.assertEqual(self.rulings(one, two, self.answer(words)), picks)
        interrupted = self.answer("Not yet", protocolMessageID="other")
        self.assertFalse(self.rulings(one, interrupted, two, self.answer("All recommended")))
        self.assertFalse(self.rulings(one, interrupted, two, self.answer("a")))
        self.assertFalse(self.rulings(one, self.answer("a")))
        self.assertFalse(self.rulings(one, {**one, "protocolMessageID": "duplicate"}, self.answer("All recommended")))
        self.publish(one, two, self.answer("1a and 2b"))
        self.enter()
        for key, letter in many.items():
            result = self.ok("reply-card", *self.source, "--part", key, "--text", "1a and 2b", *self.writer())
            self.assertEqual(result["receipt"]["observation"]["permission"]["choice"], letter)

    def test_a_reply_stores_the_option_it_picks_when_each_decision_is_its_own_file(self):
        one, two = self.show(), self.show("D2", question="Which second date?")
        self.ledger("migrate")
        words = "1 and D2 both b"  # the words name no option beside D1's number, so only the reply's reader knows
        self.publish(one, two, self.answer(words))
        self.enter()
        for key in ("D1", "D2"):
            self.ok("reply-card", *self.source, "--part", key, "--text", words, *self.writer())
            record = json.loads((self.root / f".nthplusio-skills/decisions/{key}.json").read_text())
            self.assertEqual((record["ruling"]["choice"], record["ruling"]["words"], record["holds"]),
                             (1, words, "Keep local time"))

    def test_a_reply_binds_while_its_answer_waits_to_be_confirmed(self):
        self.ledger(*action("Add the DNS record for the new host?", "Add it in the registrar's DNS page.",
                            because="Only you hold the account.", why="Dates differ", now="Unsettled",
                            blocks=["one/dates"]))
        card = self.present("D1")
        self.ledger("migrate")
        reply = self.answer("D1 done")
        self.publish(card, reply)
        self.enter()
        self.ledger("answer", "D1", "--holds", "The DNS record for the new host is in place.", "--source", "owner",
                    "--where", "M-original", "--words", "D1 done", "--at", reply["createdAt"])
        receipt = self.ok("reply-card", *self.source, "--text", "D1 done", *self.writer())
        self.assertEqual(receipt["receipt"]["observation"]["permission"]["choice"], "done")
        self.assertEqual([item["id"] for item in self.ok("next")["decisionQueue"]["toConfirm"]], ["D1"])

    def test_only_original_visible_answers_after_the_card(self):
        card = self.show()
        answer = self.answer("1a")
        meta, blocks = answer["meta"], answer["content"]
        quick = {**meta, "quickReply": "I'll record that next.", "steer": True, "quickReplyPending": True,
                 "quickReplyAfterDelivery": True}
        delivered = {**answer, "meta": quick, "content": blocks[:1]}
        self.assertEqual(self.rulings(card, delivered), {"D1": "a"})
        self.assertEqual(self.rulings(card, self.owner("D1a", createdAt=ago(0))), {"D1": "a"})
        cases = [{**answer, "meta": {**meta, k: v}} for k, v in (("fromExecutorThreadID", "child"),
                 ("threadSend", {}), ("fromAutomation", True), ("fromUserID", "other"), ("edited", True),
                 ("isEdited", True), ("editedAt", ago(0)), ("fromWebOrApp", False), ("watchdog", True))]
        cases += [{**answer, "meta": {"sentAt": 123}}, {**answer, "protocolMessageVersion": 2},
                  {**answer, "content": blocks[:1]}, {**answer, "content": [blocks[0], {**blocks[1], "text": "other"}]},
                  {**answer, "createdAt": card["createdAt"]}, {**answer, "editedAt": ago(0)},
                  *({**delivered, "meta": {**quick, k: v}} for k in ("quickReply", "steer", "quickReplyPending",
                    "quickReplyAfterDelivery") for v in (None, False, "")),
                  {**delivered, "meta": {**quick, "quickReply": True}}, {**delivered, "protocolMessageVersion": 2},
                  {**delivered, "meta": {**quick, "editedAt": ago(0)}}, {**delivered, "fromExecutorThreadID": "child"},
                  self.answer("[orchestrating-work:watchdog] 1a"), self.answer("1a if approved"), self.answer("> 1a")]
        for candidate in cases:
            self.publish(card, candidate)
            why = self.refused("reply-card", *self.source, "--text", candidate["content"][0]["text"], *self.writer())
            self.assertIn("fresh direct reply", why)
        self.assertFalse(self.rulings(answer, card))
        for block in ({"type": "thinking"}, {"type": "tool_use"}, {"type": "text", "hidden": True}):
            self.assertFalse(self.rulings({**card, "content": [{**card["content"][1], **block}]}, answer))

    @unittest.skipUnless(shutil.which("bun"), "bun is needed for the Amp hook")
    def test_real_pointer_and_claim_then_edit(self):
        self.publish()
        self.enter()
        self.observe()
        card = self.show(claim=True)
        answer = self.answer("1a")
        answer["content"][1]["text"] = test_run.Hooks.amp_event(self, "lead", "", "1a")["message"]["content"]
        self.publish(card, answer)
        self.enter()
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.ok("reply-card", *self.source, "--text", "1a", *self.writer())
        self.publish(card, {**answer, "editedAt": ago(0)})
        self.enter()
        self.observe()
        self.assertNotIn("dates", self.ok("next")["launchable"])
        self.refused("reserve", "--task", "dates")

    def test_confirmation_needs_previous_delivery_and_never_raises_a_limit(self):
        one, two = self.show(), self.show("D2", question="Which other date?")
        self.record_answer("Use the first choice")
        self.record_answer("Prefer local dates", "D2")
        self.publish(one, two)
        prompt = self.lookup("confirm", "D1", "D2")
        self.assertEqual(prompt.returncode, 0, prompt.stderr)
        recap = {**one, "protocolMessageID": "recap", "createdAt": ago(0),
                 "content": [{"type": "text", "text": prompt.stdout.strip()}]}
        answer = self.answer("Confirm D1a, D2b")
        self.assertFalse(self.rulings(one, recap, answer))
        self.assertNotEqual(self.lookup("confirm", "D1", "D2").returncode, 0)
        self.assertFalse(self.rulings(one, two, recap, self.answer("Confirm D1, D2")))
        self.assertEqual(self.rulings(one, two, recap, answer), {"D1": "a", "D2": "b"})
        self.enter()
        self.link("D1", "budget", reject=True)
        self.link("D1")
        self.link("D2")
        self.refused("budget", "--decision", "D2", "--unlimited", *self.writer())
        limit = self.show("D3", self.launch_options(1),
                          question=f"Worker start limit for goal {self.goal}?")
        self.record_answer("D3b", "D3")
        self.publish(one, two, recap, answer, limit)
        self.assertNotEqual(self.lookup("confirm", "D1", "D3").returncode, 0)

    def test_answer_from_the_export_reaches_a_reservation(self):
        self.publish(self.show(), self.answer("D1a"))
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.reserve_dates()

    def test_set_and_release_owner_limit(self):
        zero, release = self.launch_options()
        first = self.show(options=(zero, release), question=f"Worker start limit for goal {self.goal}?")
        words = "D1a. " + zero
        answer = self.answer(words)
        self.publish(first, answer)
        self.enter()
        self.record_answer(words, where="M-original", at=answer["createdAt"])
        self.link(purpose="budget")
        self.refused("budget", "--decision", "D1", "--unlimited", *self.writer())
        self.refused("budget", "--decision", "D1", "--ceiling", "5", *self.writer())
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        self.assertIn("ceiling 0", self.refused("reserve", "--task", "dates"))
        second = self.show("D2", self.launch_options(1),
                           question=f"Worker start limit for goal {self.goal}?")
        words = "D2b. " + release
        self.publish(first, answer, second, self.answer(words, protocolMessageID="second"))
        self.enter()
        self.ok("reply-card", "--source-ref", "second", "--principal", "owner", "--text", words, *self.writer())
        self.ok("budget", "--decision", "D2", "--unlimited", *self.writer())
        self.reserve_dates()

    def test_linked_limit_needs_words_from_the_original_not_the_ledger(self):
        zero, release = self.launch_options()
        card = self.show(options=(release, zero),
                         question=f"Worker start limit for goal {self.goal}?")
        self.record_answer(release)
        for words in ("a", "D1a", "All recommended", "D1a. " + zero):
            with self.subTest(words=words):
                self.publish(card, self.answer(words))
                hint = "one ready-made reply" if words == "All recommended" else "offer the exact option as a ready-made reply"
                self.assertIn(hint, self.link(purpose="budget", reject=True))
                self.refused("budget", "--decision", "D1", "--unlimited", *self.writer())
        answer = self.answer("D1a. " + release)
        self.publish(card, answer)
        self.link(purpose="budget")
        self.ok("budget", "--decision", "D1", "--unlimited", *self.writer())
        self.enter()
        self.assertIsNone(self.ok("next")["launchBudget"]["reason"])
        self.publish(card, {**answer, "fromExternalPlatform": True})
        self.enter()
        self.assertIn("Reconcile launch ruling", self.ok("next")["launchBudget"]["reason"])
        self.refused("reserve", "--task", "dates")

    def test_a_gap_in_the_leads_messages_is_not_blamed_on_the_launch_ruling(self):
        release = self.launch_options()[1]
        card = self.show(options=self.launch_options(), question=f"Worker start limit for goal {self.goal}?")
        self.publish(card, self.answer("D1b. " + release))
        self.record_answer("D1b. " + release)
        self.link(purpose="budget")
        self.ok("budget", "--decision", "D1", "--unlimited", *self.writer())
        self.enter()
        self.assertIsNone(self.ok("next")["launchBudget"]["reason"])
        saved = self.export.read_text()
        self.export.unlink()
        self.assertIn("gap", self.ok("intake-sync", "--role", "lead", *self.writer())["receipt"])
        reason = self.ok("next")["launchBudget"]["reason"]
        self.assertIn("intake-sync --role lead", reason)
        self.assertNotIn("Reconcile launch ruling", reason)
        self.refused("reserve", "--task", "dates")
        self.export.write_text(saved)
        self.ok("intake-sync", "--role", "lead", *self.writer())
        self.assertIsNone(self.ok("next")["launchBudget"]["reason"])

    def test_saved_amp_part_cannot_supply_a_launch_permission(self):
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
        self.publish()
        at = ago(0)
        self.ledger("import", "--kind", "ask", "--question", f"Worker start limit for goal {self.goal}?",
                    "--ruling", "D1a", "--where", "M-original", "--at", at)
        host = self.original("M-original", "ruling", "D1a", at=at, conversation="planner", purpose="budget", ceiling=None)
        self.host_file.write_text(json.dumps({**host, "host": "Amp"}))
        why = self.refused("link-ruling", "--decision", "D1", "--purpose", "budget", "--conversation", "planner",
                           *self.source, *self.writer())
        self.assertIn("offer the exact option as a ready-made reply", why)
        self.refused("budget", "--decision", "D1", "--unlimited", *self.writer())

    def test_ruling_before_lead_creation_does_not_reopen_old_requests(self):
        self.publish(self.show(at=ago(5)), self.answer("D1a", createdAt=ago(4)))
        self.enter()
        self.assertEqual(self.ok("next")["intake"], [])
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def test_historical_ledger_can_name_the_option_and_thread(self):
        self.publish(self.show(), self.answer("D1a"))
        self.enter()
        self.record_answer("Use UTC")
        self.link()
        self.reserve_dates()

    def test_history_cannot_relabel_an_answer_or_redirect_its_part(self):
        one, two = self.show(), self.show("D2", question="Which second date?")
        self.publish(one, two, self.answer("D1a, D2b"))
        self.enter()
        self.record_answer("Keep local time")
        self.record_answer("Keep local time", "D2")
        self.assertIn("conflicting option", self.link(reject=True))
        self.refused("link-ruling", "--decision", "D2", "--purpose", "design", "--part", "D1", *self.source, *self.writer())
        self.link("D2")


class AttachedCard(CardFixture):
    def attach(self, words):
        item, = self.ok("next")["intake"]
        self.assertEqual((item["source"], item["part"]), ("M-original", "1"))
        task = {**self.research, "name": "convert", "scopedGoal": "Convert both dates", "request": item["id"],
                "seatReason": "Resolve ambiguous offsets", "acceptance": ["Both dates use the chosen offset"]}
        self.plan(self.research, task, {**self.review, "dependsOn": ["dates", "convert"]}, rootSlug="one",
                  repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        self.ok("record", "--kind", "directive", *self.source, "--text", words, *self.writer())
        self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "attach",
                "--link", "convert", "--reason", "Use the approved conversion", *self.writer())
        self.observe()

    def prepare(self, words):
        card, answer = self.show(), self.answer(words)
        self.publish(card, answer)
        self.enter()
        self.ok("reply-card", *self.source, "--text", words, *self.writer())
        self.attach(words)
        return card, answer

    def reserve(self, *args):
        brief = self.quality("brief", "--task", "convert", "--decision", "D1", *args)
        self.assertEqual(brief.returncode, 0, brief.stderr)
        self.ok("reserve", "--task", "convert")
        self.assertTrue(self.row("convert")["reserved"])

    def test_numbered_answer_can_also_be_the_attached_request(self):
        self.prepare("D1a")
        self.reserve()

    def test_short_answer_still_needs_the_unedited_original(self):
        card, answer = self.prepare("1a")
        for change in ({"editedAt": ago(0)}, {"createdAt": ago(1)}, {"meta": {"fromUserID": "other"}},
                       {"content": self.answer("1b")["content"]}):
            with self.subTest(change=change):
                self.publish(card, {**answer, **change})
                self.assertNotEqual(self.quality("brief", "--task", "convert", "--decision", "D1").returncode, 0)
                self.refused("reserve", "--task", "convert")
        self.publish(card, answer)
        self.reserve()

    def test_identical_words_in_another_message_do_not_supply_the_ruling(self):
        answer = self.answer("D1a")
        self.publish(self.show(at=ago(1)), {**answer, "protocolMessageID": "earlier"}, answer)
        self.enter()
        self.ok("reply-card", "--source-ref", "earlier", "--principal", "owner", "--text", "D1a", *self.writer())
        self.attach("D1a")
        self.assertIn("different source", self.quality("brief", "--task", "convert", "--decision", "D1").stderr)
        self.assertIn("different source", self.refused("reserve", "--task", "convert"))

    def test_combined_answer_needs_every_ruling_and_citation(self):
        words = "D1a D2b"
        self.publish(self.show(), self.show("D2", question="Which second date?"), self.answer(words))
        self.enter()
        self.ok("reply-card", *self.source, "--text", words, "--part", "D1", *self.writer())
        self.attach(words)
        call = ("brief", "--task", "convert", "--decision", "D1")
        self.assertIn("D2", self.quality(*call, "--decision", "D2").stderr)
        self.assertIn("D2", self.refused("reserve", "--task", "convert"))
        self.ok("reply-card", *self.source, "--text", words, "--part", "D2", *self.writer())
        self.assertIn("--decision D2", self.quality(*call).stderr)
        self.assertIn("--decision D1", self.quality("brief", "--task", "convert", "--decision", "D2").stderr)
        self.reserve("--decision", "D2")


class NumberedReplies(CardFixture):
    def test_generated_card_order_turn_position_and_silent_replacement(self):
        cards = {"D1": self.show(), "D2": self.show("D2", question="Which second date?")}
        turn = self.owner("Wait", meta={"fromUserID": "owner", "fromVoiceCall": True})
        hidden = {**turn, "content": [{**turn["content"][0], "hidden": True}]}
        turns = {"visible": turn, "silent": hidden, "raised": {**hidden, "protocolMessageVersion": 1},
                 "edited": {**turn, "editedAt": ago(0)}, "unreadable": {**turn, "collapsed": True},
                 "hidden edit": {**hidden, "meta": {**turn["meta"], "isEdited": True}}}
        for replaced in (False, True):
            if replaced:
                revised(self.ledger, "replace", "D2", now="Changed")
                self.ledger("render")
            for kind, event in turns.items():
                messages = []
                for order, pos, words in product((("D1", "D2"), ("D2", "D1")), range(3),
                                                 ("a", "B.", "option (c)", "d please", "D1a, b", "All recommended")):
                    source = f"answer-{len(messages)}"
                    group = [cards[k] for k in order]
                    group.insert(pos, event)
                    for item in group:
                        messages.append({**item, "protocolMessageID": f"event-{len(messages)}"})
                    messages.append(self.answer(words, protocolMessageID=source))
                self.publish(*messages)
                result = self.lookup()
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = [(r["id"], r["part"]) for r in json.loads(result.stdout) if r["kind"] == "ruling"]
                self.assertFalse(rows, (replaced, kind))

    def test_number_required_even_with_one_card_and_an_explicit_part(self):
        card = self.show()
        self.publish(card)
        self.enter()
        path = self.root / ".nthplusio-skills/decisions.json"
        original = path.read_bytes()
        for words in ("a", "B", "(c)", "option d.", "a please", "I pick b", "D1a and b", "b. Keep local time"):
            self.publish(card, self.answer(words))
            why = self.refused("reply-card", *self.source, "--text", words, "--part", "D1", *self.writer())
            self.assertIn("card number", why)
            self.assertEqual(path.read_bytes(), original)

    def test_replaced_card_in_same_message_invalidates_every_part(self):
        first = self.show()
        second = self.show("D2", question="Which second date?")
        first["content"][1]["text"] += "\n\n" + second["content"][1]["text"]
        revised(self.ledger, "replace", "D2", now="Changed")
        self.ledger("render")
        self.publish(first, self.answer("D1a, D2a"))
        self.enter()
        for key in ("D1", "D2"):
            why = self.refused("reply-card", *self.source, "--part", key, "--text", "D1a, D2a", *self.writer())
            self.assertIn("D2 was replaced", why)
        self.assertFalse(self.ok("next")["decisionQueue"]["pendingReplies"])

    def test_visible_receipt_blocks_hidden_voice_even_without_version_or_edit_marker(self):
        first = self.show()
        voice = self.owner("Wait", protocolMessageID="voice", meta={"fromUserID": "owner", "fromVoiceCall": True},
                           createdAt=ago(0))
        self.publish(first, voice)
        self.enter()
        self.assertEqual([r["source"] for r in self.ok("next")["intake"]], ["voice"])
        voice["content"][0]["hidden"] = True
        second = self.show("D2", question="Which second date?")
        self.publish(first, voice, second, self.answer("All recommended"))
        self.enter()
        self.assertFalse([r for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"])
        why = self.refused("reply-card", *self.source, "--part", "D2", "--text", "All recommended", *self.writer())
        self.assertIn("one ready-made reply", why)

    def test_review_sequences_cannot_create_an_unnamed_ruling(self):
        one = self.show(at=ago(5))
        two = self.show("D2", question="Which units?", at=ago(3))
        mid = self.answer("D1b", protocolMessageID="mid", createdAt=ago(4))
        hidden = {**one, "protocolMessageID": "hidden", "content": [{"type": "text", "text": "Wait", "hidden": True}]}
        words = "All recommended"
        answer = self.answer(words)
        path = self.root / ".nthplusio-skills/decisions.json"
        self.publish(one, mid, two, answer)
        self.enter()
        for cards, key in (((one, two), "D1"), ((one, hidden, two), "D2"), ((two,), "D2")):
            with self.subTest(displays=len(cards)):
                before = path.read_bytes()
                self.publish(*cards, answer)
                self.enter()
                why = self.refused("reply-card", *self.source, "--part", key, "--text", words, *self.writer())
                self.assertIn("D7a, D8b", why)
                self.assertEqual(path.read_bytes(), before)
                if key == "D1":
                    revised(self.ledger, "replace", "D1", now="New information")
                    self.ledger("render")
                    self.enter()


class HistoricalCards(CardFixture):
    previous = "39ffefa13e2c2ae4aaf3484a95255cd424715b99"
    upgraded = False

    def show(self, *args, **kwargs):
        """Until the upgrade, the earlier version writes the card, with its recommendation as free text."""
        if self.upgraded:
            return super().show(*args, **kwargs)
        with patch.object(test_run, "DECISIONS", self.old / "scripts/decisions.py"):
            return super().show(*args, **kwargs)

    def begin(self, slug):
        self.old = Path(self.briefs.name) / "previous"
        archive = subprocess.run(["git", "archive", "--format=zip",
                                  self.previous + ":skills/scoussens-skills/orchestrating-work"],
                                 cwd=test_run.SKILL.parents[2], capture_output=True)
        if archive.returncode:
            self.skipTest("The previous recorder is unavailable in this checkout")
        with zipfile.ZipFile(io.BytesIO(archive.stdout)) as source:
            source.extractall(self.old)
        with self.previous_writer():
            return super().begin(slug)

    @contextmanager
    def previous_writer(self):
        script = self.old / "scripts/run.py"
        with patch.multiple(test_run, SCRIPT=script, DECISIONS=self.old / "scripts/decisions.py"), \
                patch.object(test_acceptance, "SCRIPT", script):
            yield

    def upgrade(self):
        subprocess.check_output([sys.executable, "-B", SCRIPT.with_name("recover.py"), "migrate", "--root", self.root,
                                 "--handle", "lead", "--previous-skill", self.old, "--apply", "--cutover"], env=self.env)
        self.upgraded = True
        self.enter()


class UpgradeBatches(HistoricalCards):
    def test_numbered_era_receipts_still_check_intervening_turns(self):
        first = self.show()
        voice = self.owner("Wait", protocolMessageID="voice", meta={"fromUserID": "owner", "fromVoiceCall": True},
                           content=[{"type": "text", "hidden": True, "text": "Wait"}])
        second = self.show("D2", question="Which second date?")
        answer = self.answer("All recommended")
        self.publish(first, voice, second, answer)
        with self.previous_writer():
            self.enter()
            for key in ("D1", "D2"):
                self.ok("reply-card", *self.source, "--part", key, "--text", "All recommended", *self.writer())
        self.upgrade()
        self.observe()
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded both answers", *self.writer())
        self.ok("review-decisions", "--impact", "Check both dates", "--area", "R1", "research", "dates")
        args = ("brief", "--task", "dates", "--decision", "D1", "--decision", "D2")
        self.quality(*args).check_returncode()
        self.assertIn("dates", self.ok("next")["launchable"])
        self.publish(first, {**voice, "protocolMessageVersion": 1}, second, answer)
        self.enter()
        self.observe()
        self.assertNotIn("dates", self.ok("next")["launchable"])
        self.assertIn("hidden or edited", self.quality(*args).stderr)
        self.refused("reserve", "--task", "dates")


class NamedButtons(unittest.TestCase):
    def test_only_the_named_button_records_and_reserves(self):
        for size in (1, 2, 3):
            with self.subTest(size=size):
                case = CardFixture()
                self.addCleanup(case.doCleanups)
                case.setUp()
                keys = [f"D{i + 1}" for i in range(size)]
                cards = [case.show(k, question=f"Which date for {k}?") for k in keys]
                words = ", ".join(k + letter for k, letter in zip(keys, "aba"))
                body = "\n\n".join(c["content"][1]["text"] for c in cards)
                cards[0]["content"][1]["text"] = f"{body}\n\n<suggested-replies>\n{words}\n</suggested-replies>"
                path = case.root / ".nthplusio-skills/decisions.json"
                before = path.read_bytes()
                messages = [cards[0]]
                for index, shortcut in enumerate(("All recommended", "  ALL  RECOMMENDED. ", "aLl\nrecommended")):
                    messages.append(case.answer(shortcut, protocolMessageID=f"shortcut-{index}"))
                case.publish(*messages)
                case.enter()
                for shortcut in messages[1:]:
                    for key in keys:
                        why = case.refused("reply-card", "--source-ref", shortcut["protocolMessageID"], "--principal", "owner",
                                           "--text", shortcut["content"][0]["text"], "--part", key, *case.writer())
                        self.assertIn("one ready-made reply", why)
                        self.assertIn("D7a, D8b", why)
                    self.assertEqual(path.read_bytes(), before)
                case.publish(*messages, case.answer(words))
                case.enter()
                for key, letter in zip(keys, "aba"):
                    receipt = case.ok("reply-card", *case.source, "--text", words, "--part", key, *case.writer())["receipt"]
                    self.assertEqual(receipt["observation"]["permission"]["choice"], letter)
                for item in case.ok("next")["intake"]:
                    case.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                            "--reason", "Recorded only the numbered answers", *case.writer())
                case.observe()
                case.ok("review-decisions", "--impact", "Check dates", "--area", "R1", "research", "dates")
                brief = case.quality("brief", "--task", "dates", *(arg for k in keys for arg in ("--decision", k)))
                self.assertEqual(brief.returncode, 0, brief.stderr)
                case.ok("reserve", "--task", "dates")


class RecordedBatches(unittest.TestCase):
    def test_newly_readable_earlier_card_keeps_the_original_receipt(self):
        for revision in (HistoricalCards.previous, "00f74b7d87859b01d7c63a865083058e77424952"):
            for words in ("All recommended", "D2a"):
                with self.subTest(revision=revision, words=words):
                    case = HistoricalCards()
                    case.previous = revision
                    self.addCleanup(case.doCleanups)
                    case.setUp()
                    with case.previous_writer():
                        first = case.show(question="Which units?", at=ago(5), block="one/review")
                        first["content"][1]["text"] += "\n\n~~Done~~"
                        mid = case.answer("Not yet", protocolMessageID="mid", createdAt=ago(4))
                        second = case.show("D2", at=ago(3))
                        answer = case.answer(words)
                        case.publish(first, mid, second, answer)
                        case.enter()
                        case.ok("reply-card", *case.source, "--part", "D2", "--text", words, *case.writer())
                    case.upgrade()
                    case.observe()
                    case.link("D2")
                    case.refused("reply-card", *case.source, "--part", "D1", "--text", words, *case.writer())
                    case.publish(first, mid, {**second, "protocolMessageID": "other"}, answer)
                    case.link("D2", reject=True)

    def test_generated_sibling_changes_preserve_only_recorded_parts(self):
        for size, action in product((2, 3), ("keep", "replace", "supersede")):
            with self.subTest(size=size, action=action):
                case = HistoricalCards()
                self.addCleanup(case.doCleanups)
                case.setUp()
                self.replay(case, size, action)

    def replay(self, case, size, action):
        keys = [f"D{i}" for i in range(1, size + 1)]
        other = keys[0] if size == 2 else keys[-1]
        cards = [case.show(k, question=f"Which date for {k}?", at=ago(5 - i),
                           block="one/review" if k == other and action == "replace" else "one/dates")
                 for i, k in enumerate(keys)]
        voice = case.owner("Wait", protocolMessageID="voice", meta={"fromUserID": "owner", "fromVoiceCall": True},
                           content=[{"type": "text", "hidden": True, "text": "Wait"}])
        words = "All recommended"
        answer = case.answer(words)
        messages = [cards[0], voice, *cards[1:], answer]
        case.publish(*messages)
        with case.previous_writer():
            case.enter()
            for key in (keys if size == 2 else reversed(keys)):
                if key != other or action != "replace":
                    case.ok("reply-card", *case.source, "--part", key, "--text", words, *case.writer())
        case.upgrade()
        if action == "supersede":
            new = f"D{size + 1}"
            messages.extend([case.show(new, question="Change the date?"), case.answer(new + "b", protocolMessageID="later")])
            case.publish(*messages)
            case.enter()
            case.ok("reply-card", "--source-ref", "later", "--principal", "owner", "--part", new,
                    "--text", new + "b", *case.writer())
            case.ledger("supersede", other, "--by", new, "--drop-open")
        if action == "replace":
            revised(case.ledger, "replace", other, now="New information",
                    options=choices(("Use UTC", "Keep local time"), "It fits."), no_recommendation=None)
            case.ledger("render")
        for item in case.ok("next")["intake"]:
            case.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded the answers", *case.writer())
        case.observe()
        current = [k for k in keys if k != other or action == "keep"]
        brief = ("brief", "--task", "dates", *(arg for k in current for arg in ("--decision", k)))
        for resume in (False, True):
            if resume:
                case.enter()
                case.observe()
                self.assertIn("dates", case.ok("next")["launchable"])
            for key in current:
                case.link(key)
            if not resume:
                case.ok("review-decisions", "--impact", "Check dates", "--area", "R1", "research", "dates")
            self.assertIn("dates", case.ok("next")["launchable"])
            rows = json.loads(case.lookup().stdout)
            self.assertEqual([r["part"] for r in rows if r["kind"] == "ruling" and r["id"] == "M-original"], current)
            result = case.quality(*brief)
            self.assertEqual(result.returncode, 0, result.stderr)
            case.ok("reserve", "--task", "dates")
            case.observe()
            case.ok("release", "--task", "dates")
        if action != "keep":
            case.link(other, reject=True)
            case.refused("reply-card", *case.source, "--part", other, "--text", words, *case.writer())
        sibling = cards[keys.index(other)]
        changed = deepcopy(sibling)
        changed["content"][1]["text"] = changed["content"][1]["text"].replace("Use UTC", "Use local time")
        for original, change in ((voice, {**voice, "editedAt": ago(0)}), (sibling, changed),
                                 (answer, case.answer("D1b", createdAt=answer["createdAt"]))):
            case.publish(*(change if m is original else m for m in messages))
            case.link(current[0], reject=True)
            self.assertNotEqual(case.quality(*brief).returncode, 0)
            case.refused("reserve", "--task", "dates")
            case.enter()
            case.observe()
            self.assertNotIn("dates", case.ok("next")["launchable"])

    def test_late_part_cannot_borrow_another_parts_receipt(self):
        case = HistoricalCards()
        self.addCleanup(case.doCleanups)
        case.setUp()
        cards = [case.show(key, question=f"Which date for {key}?") for key in ("D1", "D2", "D3")]
        voice = case.owner("Wait", protocolMessageID="voice", meta={"fromUserID": "owner", "fromVoiceCall": True},
                           createdAt=ago(0))
        voice["content"][0]["hidden"] = True
        answer = case.answer("All recommended")
        messages = [cards[0], voice, *cards[1:], answer]
        case.publish(*messages)
        call = ("reply-card", *case.source, "--text", "All recommended", "--part")
        with case.previous_writer():
            case.enter()
            case.ok(*call, "2", *case.writer())
        case.upgrade()
        self.assertIn("one ready-made reply", case.refused(*call, "3", *case.writer()))
        revised(case.ledger, "replace", "D1", now="Changed",
                options=choices(("Use UTC", "Keep local time"), "It fits."), no_recommendation=None)
        case.ledger("render")
        case.enter()
        self.assertEqual(case.ok(*call, "2", *case.writer())["receipt"]["decision"], "D2")
        self.assertIn("one ready-made reply", case.refused(*call, "3", *case.writer()))
        voice["content"][0]["hidden"] = False
        case.publish(*messages)
        case.enter()
        voice["content"][0]["hidden"] = True
        case.publish(*messages)
        case.enter()
        self.assertIn("hidden after being visible", case.link("D2", reject=True))


class VoiceCalls(CardFixture):
    def hidden(self, words, ref):
        message = self.answer(words, protocolMessageID=ref, meta={"fromUserID": "owner", "sentAt": 123,
                                                               "fromVoiceCall": True, "steer": True})
        message["content"][0]["hidden"] = True
        return message

    def test_hidden_call_is_covered_without_interrupting_the_card_or_authorizing_anything(self):
        card = self.show()
        silent = self.hidden("D1b", "silent")
        grant = self.hidden(self.message["content"][0]["text"], "grant")
        self.publish(card, silent, self.answer("D1a"), grant)
        self.enter()
        result = self.lookup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([(r["id"], r["kind"]) for r in json.loads(result.stdout)],
                         [("M-original", "request"), ("card-D1", "card"), ("M-original", "ruling")])
        self.assertEqual([r["source"] for r in self.ok("next")["intake"]], ["M-original"])
        self.query("pending", "--recorded", "--message-id", "grant")
        self.refused("grant", "--action", "push", "--target", "feature", "--principal", "owner", "--source-ref", "grant",
                     *self.direct, *self.writer())
        self.refused("reply-card", "--source-ref", "silent", "--principal", "owner", "--text", "D1b", *self.writer())
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.reserve_dates()

    def test_skip_requires_an_owner_voice_marker_and_only_hidden_text(self):
        silent = self.hidden("D1a", "silent")
        self.publish({**silent, "meta": {"fromUserID": "owner"}})
        self.assertNotEqual(self.lookup().returncode, 0)
        self.publish({**silent, "meta": {"fromVoiceCall": True}})
        self.assertNotEqual(self.lookup().returncode, 0)
        for marker in (None, False, 1, "true"):
            self.publish({**silent, "meta": {**silent["meta"], "fromVoiceCall": marker}})
            self.assertNotEqual(self.lookup().returncode, 0)
        for block in ({"type": "image"}, {"type": "image", "hidden": True}, {"type": "unknown", "hidden": True},
                      {"type": "text", "hidden": True}, {"type": "text", "text": " "}):
            self.publish({**silent, "content": [*silent["content"], block]})
            self.assertNotEqual(self.lookup().returncode, 0)
        visible = self.answer("D1a")
        visible["meta"]["fromVoiceCall"] = True
        for kind in ("image", "unknown"):
            self.publish({**visible, "content": [*visible["content"], {"type": kind}]})
            self.assertNotEqual(self.lookup().returncode, 0)
        self.publish(self.show(at=ago(1)), visible)
        self.enter()
        self.assertEqual([r["source"] for r in self.ok("next")["intake"]], ["M-original"])
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())


class HostNote:
    """The host writes some user messages itself: a tool result with a hidden note beside it, and no sender."""
    result = {"type": "tool_result", "run": {"status": "done"}, "toolUseID": "tool-1"}
    quick_reply = {"type": "text", "hidden": True, "text": '\n<amp_quick_reply>After you read the user\'s message "...", '
                                                          'a quick reply from you was shown to the user: "..."'}

    def note(self, *blocks, meta=None):
        return {"role": "user", "protocolMessageID": "M-note", "protocolMessageVersion": 1, "createdAt": ago(0),
                "meta": meta or {}, "content": list(blocks) or [self.result, self.quick_reply]}


class HostNotes(HostNote, CardFixture):
    def read(self, *messages):
        self.publish(*messages)
        done = self.lookup()
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def intake(self):
        self.enter()
        return [item["source"] for item in self.ok("next")["intake"]]

    def test_a_note_is_passed_over_and_the_owners_messages_are_read_as_before(self):
        first, second = (self.owner(words, protocolMessageID=ref)
                         for ref, words in (("first", "Check the dates"), ("second", "Then report")))
        self.assertEqual(self.read(first, self.note(), second), self.read(first, second))
        self.publish(first)
        self.assertEqual(self.intake(), ["first"])
        self.publish(first, self.note(), second)
        self.assertEqual(self.intake(), ["first", "second"])
        self.refused("grant", "--action", "push", "--target", "feature", "--principal", "owner", "--source-ref",
                     "M-note", *self.direct, *self.writer())

    def test_a_reply_is_matched_to_its_card_with_a_note_before_or_after_the_card(self):
        card, answer = self.show(), self.answer("D1a")
        without = self.read(card, answer)
        self.assertIn('"choice": "a"', without)
        for after_card, messages in ((False, (self.note(), card, answer)), (True, (card, self.note(), answer))):
            with self.subTest(after_card=after_card):
                self.assertEqual(self.read(*messages), without)
        self.publish(self.note(), card, answer)
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def test_a_note_after_a_launch_ruling_does_not_hold_the_next_launch(self):
        release = "D1b. " + self.launch_options()[1]
        card = self.show(options=self.launch_options(), question=f"Worker start limit for goal {self.goal}?",
                         block="one/review")  # so the task reserved below waits on the limit alone
        answer = self.answer(release)
        self.publish(card, answer)
        self.enter()
        self.ok("reply-card", *self.source, "--text", release, *self.writer())
        self.ok("budget", "--decision", "D1", "--unlimited", *self.writer())
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded the owner's answer", *self.writer())
        self.observe()
        self.ok("review-decisions", "--impact", "Check dates against the limit", "--area", "R1", "research", "dates")
        self.publish(card, answer, self.note())
        self.ok("reserve", "--task", "dates")

    def test_any_other_shape_is_refused_as_before(self):
        result, quick_reply = self.result, self.quick_reply
        for case, message in {
                "a visible block of another kind": self.note(result, quick_reply, {"type": "image"}),
                "a hidden block that is not text": self.note(result, quick_reply, {"type": "image", "hidden": True}),
                "hidden text without its words": self.note(result, {"type": "text", "hidden": True}),
                "a hidden tool result": self.note({**result, "hidden": True}, quick_reply),
                "hidden text alone": self.note(quick_reply),
                "the owner named": self.note(meta={"fromUserID": "owner"}),
                "a voice call": self.note(meta={"fromVoiceCall": True}),
                "an unclear voice marker": self.note(meta={"fromVoiceCall": "true"})}.items():
            with self.subTest(case):
                self.publish(message)
                self.assertIn("inspect the non-text original in the lead conversation", self.lookup().stderr)

    def test_a_note_from_another_sender_is_read_and_not_routed_as_before(self):
        first = self.owner("Check the dates", protocolMessageID="first")
        for meta in ({"fromUserID": "other"}, {"fromAutomation": True}):
            with self.subTest(meta=meta):
                self.assertEqual(self.read(first, self.note(meta=meta)), self.read(first))

    def test_visible_words_beside_a_tool_result_are_still_the_owners(self):
        words = {"type": "text", "text": "Check the third source too"}
        self.publish(self.note(self.result, words, self.quick_reply, meta={"fromUserID": "owner"}))
        self.assertEqual(self.intake(), ["M-note"])


class HostNotesAcrossUpgrade(HostNote, HistoricalCards):
    """Records with the recorder as it was before it passed over a note, then reads with today's."""

    @property
    def previous(self):
        """The commit before the first one that passes over a note, on whichever branch the change was applied."""
        added = subprocess.run(["git", "log", "--format=%H", "-S", "def wordless", "--", "scripts/intake.py"],
                               cwd=test_run.SKILL, capture_output=True, text=True).stdout.split()
        return added[-1] + "^" if added else "HEAD"

    def limit(self):
        """A card about the launch limit, and the owner's reply that lifts it. Neither task waits on the decision
        except through the limit."""
        words = "D1b. " + self.launch_options()[1]
        card = self.show(options=self.launch_options(), question=f"Worker start limit for goal {self.goal}?",
                         block="one/review", at=ago(10))
        return card, self.answer(words), ("reply-card", *self.source, "--text", words)

    def record(self, reply):
        self.ok(*reply, *self.writer())
        self.ok("budget", "--decision", "D1", "--unlimited", *self.writer())

    def assert_the_next_launch_is_accepted(self):
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded the owner's answer", *self.writer())
        self.observe()
        self.ok("review-decisions", "--impact", "Check dates against the limit", "--area", "R1", "research", "dates")
        self.assertIsNone(self.ok("next")["launchBudget"]["reason"])
        self.ok("reserve", "--task", "dates")

    def test_a_ruling_recorded_after_a_note_older_than_the_lead_is_not_held(self):
        with self.previous_writer():
            card, answer, reply = self.limit()
            self.publish(card, {**self.note(), "createdAt": ago(9)}, answer)
            self.enter()
            self.record(reply)
        self.upgrade()
        self.assert_the_next_launch_is_accepted()

    def test_a_ruling_recorded_before_a_newer_note_is_not_held(self):
        with self.previous_writer():
            card, answer, reply = self.limit()
            self.publish(card, answer)
            self.enter()
            self.record(reply)
            self.publish(card, answer, self.note())
            self.assertIn("inspect the non-text original",
                          self.refused("budget", "--decision", "D1", "--unlimited", *self.writer()))
        self.upgrade()
        self.assert_the_next_launch_is_accepted()

    def test_a_reply_that_a_newer_note_kept_from_being_recorded_is_recorded(self):
        with self.previous_writer():
            card, answer, reply = self.limit()
            self.publish(card, self.note(), answer)
            self.enter()
            self.assertIn("inspect the non-text original", self.refused(*reply, *self.writer()))
        self.upgrade()
        self.record(reply)
        self.assert_the_next_launch_is_accepted()


class AmpCardButtons(CardFixture):
    def accept(self, card, answer):
        self.publish(card, answer)
        self.enter()
        result = self.ok("reply-card", *self.source, "--text", answer["content"][0]["text"], *self.writer())
        return result["receipt"]["observation"]["permission"]

    def replacement(self, old, new, *, at=None):
        revised(self.ledger, "replace", old, "--at", at or ago(0), question=f"Which zone for {new}?")
        self.ledger("render")
        body = self.ledger("card", new)
        self.assertIn(f"Replaces {old}.", body)
        self.ledger("shown", new, "--where", "lead")
        return {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": "card-" + new,
                "protocolMessageVersion": 1, "createdAt": ago(0), "content": [{"type": "thinking"}, {"type": "text", "text": body}]}

    def test_replaced_replies_reject_the_whole_answer_and_name_the_latest_number(self):
        first = self.offer(self.show(), "D1a. Use UTC")
        second = self.replacement("D1", "D2")
        third = self.offer(self.replacement("D2", "D3"), "D3a. Use UTC")
        self.publish(first, second, third)
        self.enter()
        path = self.root / ".nthplusio-skills/decisions.json"
        original = path.read_bytes()
        for words in ("D1a. Use UTC", "D1a", "2 b", "D3b D1a", "2 and 3 both a", "Confirm D1a, D3b"):
            with self.subTest(words=words):
                self.publish(first, second, third, self.answer(words))
                self.assertFalse([r for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"])
                why = self.refused("reply-card", *self.source, "--text", words, *self.writer())
                self.assertIn("D3", why)
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse(self.ok("next")["decisionQueue"]["pendingReplies"])
        self.assertIn("D3", self.lookup("confirm", "D1").stderr)
        self.assertIn("D3", self.link("D2", reject=True))
        for words in ("D3a", "D3a. Use UTC"):
            self.publish(first, second, third, self.answer(words))
            rows = json.loads(self.lookup().stdout)
            self.assertEqual([(r["part"], r["shownIn"]) for r in rows if r["kind"] == "ruling"], [("D3", "card-D3")])
        self.ok("reply-card", *self.source, "--text", words, *self.writer())
        self.assertEqual([e["status"] for e in json.loads(path.read_bytes())["entries"]], ["superseded", "superseded", "answered"])

    def test_bare_choice_never_uses_replacement_time_to_guess_the_card(self):
        first = self.show(at=ago(6))
        other = self.show("D2", question="What about the second date?", at=ago(5))
        self.replacement("D1", "D3", at=ago(3))
        boundary = self.answer("Not yet", protocolMessageID="pause", createdAt=ago(5.5))
        for minutes in (4, 2):
            self.publish(first, boundary, other, self.answer("a", createdAt=ago(minutes)))
            self.assertFalse([r for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"])

    def test_claim_locks_wording_before_delivery_but_cannot_prove_a_reply(self):
        self.publish()
        self.enter()
        self.observe()
        card = self.show(claim=True)
        path = self.root / ".nthplusio-skills/decisions.json"
        original = path.read_bytes()
        card_form = json.loads(self.ledger("new", "--from", "D1"))
        for change in ({"question": "Which country?"}, {"options": choices(("Time here", "Time there"), "It fits.")}):
            edit = filed({**card_form, **change})
            attempt = subprocess.run([sys.executable, "-B", test_run.DECISIONS, "edit", "D1", edit, "--ledger", path],
                                     env=self.env, capture_output=True, text=True)
            self.assertNotEqual(attempt.returncode, 0)
            self.assertIn("replace D1", attempt.stderr)
            self.assertEqual(path.read_bytes(), original)
        self.publish(card, self.answer("D1a"))
        self.refused("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def test_a_conflicting_card_cannot_be_reset_by_reprinting_the_original(self):
        card = self.offer(self.show(), "D1a. Use UTC")
        other = self.show("D2", question="Which second date?")
        for field, prefix in product(("Which time zone?", "(b) Keep local time"),
                                     ("", f"Confirm these earlier design decisions for goal {self.goal}?\n\n")):
            changed = deepcopy(card)
            changed["protocolMessageID"] = "conflict"
            block = changed["content"][1]
            block["text"] = prefix + block["text"].replace(field, field + " instead")
            repeat = {**card, "protocolMessageID": "reprint"}
            self.publish(card, changed, repeat, other, self.answer("D1a. Use UTC"),
                         self.answer("D2a D1a", protocolMessageID="both"), self.answer("D2b", protocolMessageID="ok"))
            self.assertEqual([r["id"] for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"], ["ok"])
            self.refused("reply-card", *self.source, "--text", "D1a. Use UTC", *self.writer())

    def test_generated_launch_replies_never_change_another_goals_limit(self):
        other = self.begin("two")["goal"]
        self.use("one")
        question = f"Worker start limit for goal {self.goal}?"
        zero, release = self.launch_options()
        first = self.offer(self.show(options=(zero, release), question=question), "**D1a.** " + zero)
        answer = self.answer("D1a. " + zero)
        self.accept(first, answer)
        self.ok("budget", "--decision", "D1", "--ceiling", 0, *self.writer())
        self.assertIn("ceiling 0", self.refused("reserve", "--task", "dates"))

        options = self.launch_options(5)
        # Only the ceiling, not the open decision, should hold the dates worker.
        second = self.show("D2", options, question=question, block="one/review")
        goals = (other, self.goal[:-1], self.goal + "-extra")
        cases = []
        for goal, reverse, button, index in product(goals, (False, True), (True, False), (1, 0)):
            label = "D2" + "ab"[index] + ". "
            limit, remove = self.launch_options(5, goal)
            words = label + (limit, remove)[index]
            # The second question has no recognized heading. The earlier card can still be current.
            body = f"Decision D2: Worker start limit for goal {goal}? (a) {limit} (b) {remove}"
            if button:
                body += f"\n\n<suggested-replies>\n{words}\n</suggested-replies>"
            missed = {**second, "protocolMessageID": "missed", "content": [{"type": "text", "text": body}]}
            shown = self.offer(second, label + options[index]) if button else second
            cards = (missed, shown) if reverse else (shown, missed)
            reply = self.answer(words, protocolMessageID="second")
            cases.append((cards, reply, index))

        source = ("--source-ref", "second", "--principal", "owner")
        writer = self.writer()
        for cards, reply, index in cases:
            self.publish(first, answer, *cards, reply)
            why = self.refused("reply-card", *source, "--text", reply["content"][0]["text"], *writer)
            self.assertIn("show a new launch card", why)
        self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)
        self.assertIn("ceiling 0", self.refused("reserve", "--task", "dates"))

        self.record_answer(release, "D2")
        writer = self.writer()
        for cards, reply, index in cases:
            self.publish(first, answer, *cards, reply)
            why = self.refused("link-ruling", "--decision", "D2", "--purpose", "budget", *source, *writer)
            self.assertIn("show a new launch card", why)
        # An existing link still requires the original when applying the budget.
        words = "D2b. " + release
        correct = (first, answer, self.offer(second, words), self.answer(words, protocolMessageID="second"))
        self.publish(*correct)
        self.ok("link-ruling", "--decision", "D2", "--purpose", "budget", *source, *writer)
        writer = self.writer()
        for cards, reply, index in cases:
            self.publish(first, answer, *cards, reply)
            flags = ("--unlimited",) if index else ("--ceiling", 5)
            self.refused("budget", "--decision", "D2", *flags, *writer)
        self.publish(*correct)
        self.ok("budget", "--decision", "D2", "--unlimited", *writer)
        self.assertEqual(self.reserve_dates()["task"], "dates")

    def test_launch_card_claim_checks_every_option_against_the_current_goal(self):
        self.publish()
        self.enter()
        self.observe()
        question = f"Worker start limit for goal {self.goal}?"
        limit, release = self.launch_options(5)
        self.ledger(*asked(question, (limit, "Remove the worker start limit."), because="It fits.", why="Plan work",
                           now="Unsettled", blocks=["one/dates"]))
        for option in ("Remove the worker start limit.", self.launch_options(goal=self.goal + "-extra")[1], release):
            revised(self.ledger, "edit", "D1", options=choices((limit, option), "It fits."))
            self.ledger("render")
            self.ok("review-decisions", "--impact", "Review starts", "--area", "R1", "research", "dates")
            if option != release:
                why = self.refused("claim-card", "--decision", "D1", *self.writer())
                self.assertIn(limit, why)
                self.assertIn(release, why)
            else:
                self.ok("claim-card", "--decision", "D1", *self.writer())

    def test_old_or_misaddressed_options_cannot_authorize_even_if_the_card_matches(self):
        invalid = (("Limit this goal to 5 worker starts.", "Remove the worker start limit."),
                   self.launch_options(5, self.goal + "-extra"), self.launch_options(5, self.goal[:-1]))
        for i, (options, index) in enumerate(product(invalid, (1, 0)), 1):
            key = f"D{i}"
            card = self.show(key, options, question=f"Worker start limit for goal {self.goal}?")
            words = key + "ab"[index] + ". " + options[index]
            self.publish(self.offer(card, words), self.answer(words))
            self.assertFalse([r for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"])
            why = self.refused("reply-card", *self.source, "--text", words, *self.writer())
            self.assertIn("show a new launch card", why)
            self.record_answer(words, key)
            self.assertIn("show a new launch card", self.link(key, "budget", reject=True))
            flags = ("--unlimited",) if index else ("--ceiling", 5)
            why = self.refused("budget", "--decision", key, *flags, *self.writer())
            self.assertIn("show a new launch card", why)
            self.assertIsNone(self.ok("next")["launchBudget"])

    def test_generated_limit_restatements_cannot_reverse_the_owners_words(self):
        zero, release = self.launch_options()
        question = f"Worker start limit for goal {self.goal}?"
        first = self.show(options=(zero, release), question=question)
        answer = self.answer("D1a. " + zero)
        self.accept(first, answer)
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        second = self.show("D2", (release, zero), question=question)
        forms = ["Card D2: (a) Zero, or (b) Remove?", "**Card D2: (a) Zero, or (b) Remove? Reply D2a to stay paused.**",
                 "| Card | (a) | (b) |\n| --- | --- | --- |\n| D2 | Zero | Remove |", "[D2](notes): (a) Zero, or (b) Remove?"]
        rng = random.Random(53)
        for _ in range(32):
            pieces = ["D2", "stay paused", "release", "(a)", "D2b", "**", "#", "[", "]", "\n", "|", "?"]
            forms.append(" ".join(rng.choices(pieces, k=10)))
        messages = [first, answer]
        expected = {"D2a. " + release: "a", "D2b. " + zero: "b"}
        replies = {}
        for i, form in enumerate(forms):
            card = {**second, "protocolMessageID": f"card-{i}"}
            repeat = {**second, "protocolMessageID": f"repeat-{i}", "content": [{"type": "text", "text": form}]}
            messages.extend([card, repeat])
            for words in ("a", "D2a", "D2b", "All recommended", "D2a. " + zero, "D2b. " + release,
                          "D2a. " + release + " If safe.", *expected):
                ref = f"reply-{len(messages)}"
                messages.append(self.answer(words, protocolMessageID=ref))
                replies[ref] = words
            if i < 4:
                self.publish(first, answer, card, repeat, self.answer("D2a", protocolMessageID="second"))
                why = self.refused("reply-card", "--source-ref", "second", "--principal", "owner", "--text", "D2a", *self.writer())
                self.assertIn("offer the exact option as a ready-made reply", why)
                self.refused("budget", "--decision", "D2", "--unlimited", *self.writer())
                self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)
                self.refused("reserve", "--task", "dates")
        self.publish(*messages)
        result = self.lookup()
        self.assertEqual(result.returncode, 0, result.stderr)
        authorized = [r for r in json.loads(result.stdout) if r["kind"] == "ruling" and r["part"] == "D2"]
        self.assertEqual({r["choice"] for r in authorized}, {"a", "b"})
        for ruling in authorized:
            self.assertEqual(ruling["purpose"], "budget")
            self.assertEqual(ruling["choice"], expected.get(replies[ruling["id"]]))

    def test_non_original_markers_never_authorize_but_requests_survive(self):
        self.publish()
        self.enter()
        card = self.show()
        decision = self.answer("D1a", protocolMessageID="choice")
        self.record_answer("Use UTC")
        zero, release = self.launch_options()
        limit = self.show("D2", (release, zero),
                          question=f"Worker start limit for goal {self.goal}?")
        words = "D2a. " + release
        reply = self.answer(words, protocolMessageID="limit")
        cancel = f"Cancel goal {self.goal}"
        allow = self.message["content"][0]["text"]
        deny = allow.replace("Allow", "Deny")
        controls = [self.owner(allow), self.owner(deny, protocolMessageID="deny"),
                    self.owner(cancel, protocolMessageID="cancel"), self.owner(self.speed, protocolMessageID="work")]
        markers = ("fromPersonalAccessToken", "fromPersonalAccessTokenID", "fromExternalPlatform")
        for marker in markers:
            for nested in (False, True):
                with self.subTest(marker=marker, nested=nested):
                    def marked(message):
                        flag = {marker: "external"}
                        return {**message, "meta": {**message.get("meta", {}), **flag}} if nested else {**message, **flag}

                    self.publish(marked(card), decision, marked(limit), reply)
                    self.assertNotEqual(self.lookup("confirm", "D1").returncode, 0)
                    self.refused("reply-card", "--source-ref", "limit", "--principal", "owner", "--text", words, *self.writer())
                    self.publish(card, marked(decision), limit, marked(reply), *map(marked, controls))
                    self.enter()
                    items = self.ok("next")["intake"]
                    self.assertCountEqual([i["source"] for i in items if i["unverified"]],
                                          ["choice", "limit", "limit", "M-original", "deny", "cancel", "work"])
                    self.refused("reply-card", "--source-ref", "limit", "--principal", "owner", "--text", words, *self.writer())
                    self.refused("link-ruling", "--decision", "D1", "--source-ref", "choice", "--principal", "owner",
                                 "--purpose", "design", *self.writer())
                    self.refused(*self.grant, *self.direct, *self.writer())
                    self.refused("grant", "--action", "push", "--target", "feature", "--principal", "owner",
                                 *self.direct, "--source-ref", "deny", "--deny", *self.writer())
                    self.refused("effect", "--intend", "push", "--target", "feature", *self.writer())
                    for key, kind, text in (("work", "directive", self.speed), ("cancel", "cancel", cancel)):
                        self.refused("record", "--kind", kind, "--principal", "owner", "--source-ref", key,
                                     "--text", text, *self.writer())
                    request = next(i["id"] for i in items if i["source"] == "M-original")
                    self.refused("route", "--role", "lead", "--request", request, "--disposition", "lead",
                                 "--lead-action", "push", "--reason", "Push feature", *self.writer())
        originals = [card, decision, limit, reply]
        self.publish(*originals, *controls)
        self.enter()
        self.observe()
        self.ok("link-ruling", "--decision", "D1", "--source-ref", "choice", "--principal", "owner",
                "--purpose", "design", *self.writer())
        self.ok("reply-card", "--source-ref", "limit", "--principal", "owner", "--text", words, *self.writer())
        self.ok("budget", "--decision", "D2", "--unlimited", *self.writer())
        grant = self.ok(*self.grant, *self.direct, *self.writer())["grant"]["id"]
        op = self.ok("effect", "--intend", "push", "--target", "feature", *self.writer())["operation"]["id"]
        revoke = self.owner(f"Revoke {grant} for goal {self.goal} run one", protocolMessageID="revoke", createdAt=ago(0))
        for marker in markers:
            with self.subTest(marker=marker):
                self.publish(*originals, {**controls[0], marker: True}, *controls[1:], {**revoke, marker: True})
                self.refused("effect", "--check", op, *self.writer())
                self.publish(*originals, *controls, {**revoke, marker: True})
                self.refused("grant", "--principal", "owner", "--source-ref", "revoke", "--revoke", grant,
                             *self.direct, *self.writer())
        self.publish(*originals, *controls, revoke)
        self.assertTrue(self.ok("effect", "--check", op, *self.writer())["authorized"])
        self.ok("grant", "--principal", "owner", "--source-ref", "revoke", "--revoke", grant, *self.direct, *self.writer())

    def test_generated_visibility_for_every_part_of_a_choice(self):
        # Use historical originals so an unreadable inbox item cannot mask a reader failure.
        card = self.show(at=ago(4))
        self.record_answer("Use UTC", at=ago(3))
        self.publish(card)
        result = self.lookup("confirm", "D1")
        self.assertEqual(result.returncode, 0, result.stderr)
        prompt = {**card, "createdAt": ago(2), "content": [{"type": "text", "text": result.stdout.strip()}]}
        button = deepcopy(card)
        button["content"].append({"type": "text", "text": "<suggested-replies>\nD1a. Use UTC\n</suggested-replies>"})
        markers = [(key, True) for key in ("hidden", "collapsed", "edited", "isEdited", "deleted", "truncated", "quoted")]
        markers.extend([("visible", False), ("editedAt", ago(1)), ("deletedAt", ago(1))])
        markers.extend(("stopReason", reason) for reason in ("cancelled", "truncated", "length", "max_tokens"))
        messages, expected = [], []
        for kind, display, words in (("card", card, "D1a"), ("button", button, "D1a. Use UTC"),
                                     ("prompt", prompt, "Confirm D1a"), ("reply", card, "D1a")):
            for level in ("message", "meta", "state", "block"):
                for marker, value in [(None, None), *markers]:
                    source = f"{kind}-{level}-{marker}-{len(messages)}"
                    messages.append({**card, "protocolMessageID": "prior-" + source})
                    shown = deepcopy(display)
                    shown["protocolMessageID"] = "display-" + source
                    reply = self.owner(words, protocolMessageID=source, createdAt=ago(1))
                    target = reply if kind == "reply" else shown
                    if not marker:
                        expected.append(source)
                    elif level == "message":
                        target[marker] = value
                    elif level == "block":
                        target["content"][1 if kind == "card" else -1][marker] = value
                    else:
                        target[level] = {**target.get(level, {}), marker: value}
                    messages.extend([shown, reply])
        self.publish(*messages)
        result = self.lookup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([r["id"] for r in json.loads(result.stdout) if r["kind"] == "ruling"], expected)

    def test_conflicting_repeat_or_invisible_reply_cannot_remove_zero(self):
        zero, release = self.launch_options()
        question = f"Worker start limit for goal {self.goal}?"
        one, answer = self.show(options=(zero, release), question=question), self.answer("D1a. " + zero)
        self.accept(one, answer)
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        self.assertIn("ceiling 0", self.refused("reserve", "--task", "dates"))
        two = self.show("D2", (release, zero), question=question)
        body = two["content"][1]["text"].replace(release, "SWAP").replace(zero, release).replace("SWAP", zero)
        words = "D2a. " + release
        for case in ("Time remaining > 2 minutes.", "[Clock](https://example.org/wiki/Clock_(UTC))", "hidden", "visible"):
            with self.subTest(case=case):
                messages = [one, answer, two]
                reply = self.owner(words, protocolMessageID="second", createdAt=datetime.now(timezone.utc).isoformat())
                if case == "hidden":
                    reply["hidden"] = True
                elif case == "visible":
                    reply["content"][0]["visible"] = False
                else:
                    messages.append({**two, "protocolMessageID": "repeat", "content": [{"type": "text", "text": case + "\n\n" + body}]})
                self.publish(*messages, reply)
                self.refused("reply-card", "--source-ref", "second", "--principal", "owner", "--text", words, *self.writer())
                self.refused("budget", "--decision", "D2", "--unlimited", *self.writer())
                self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)
                self.refused("reserve", "--task", "dates")

    def test_plain_button_keeps_the_rest_of_the_request_without_granting_it(self):
        words = "D1b. Keep local time. Publish the release."
        card = self.offer(self.show(), "D1a. Use UTC", words)
        self.publish(card, self.owner(words, createdAt=datetime.now(timezone.utc).isoformat()))
        self.enter()
        reason = self.refused("reply-card", *self.source, "--text", words, *self.writer())
        self.assertIn("fresh direct reply", reason)
        self.assertEqual(len(self.query("pending")["requests"]), 3)
        self.refused("grant", "--action", "publish", "--target", "release", *self.source, *self.direct, *self.writer())
        self.refused("budget", "--decision", "D1", "--unlimited", *self.writer())
        self.refused("reserve", "--task", "dates")

    def test_bold_button_with_resume_pointer_and_claim(self):
        self.publish()
        self.enter()
        self.observe()
        card = self.offer(self.show(claim=True), "**D1a. Use** UTC", "D1b. Keep local time")
        words = "D1a. Use UTC"
        self.publish(card, self.answer(words))
        self.enter()
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.ok("reply-card", *self.source, "--text", words, *self.writer())
        self.reserve_dates()

    def test_only_the_option_sets_a_limit(self):
        zero, release = self.launch_options()
        card = self.show(options=(zero, release),
                         question=f"Worker start limit for goal {self.goal}?")
        words = "D1a. " + release
        self.publish(self.offer(card, words), self.answer(words, protocolMessageID="mismatch"))
        reason = self.refused("reply-card", "--source-ref", "mismatch", "--principal", "owner", "--text", words, *self.writer())
        self.assertIn("fresh direct reply", reason)
        words = "D1a. " + zero
        permission = self.accept(self.offer(card, "**" + words + "**"), self.answer(words))
        self.assertEqual((permission["purpose"], permission["ceiling"]), ("budget", 0))
        self.refused("budget", "--decision", "D1", "--unlimited", *self.writer())
        self.refused("budget", "--decision", "D1", "--ceiling", "2", *self.writer())
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        self.assertIn("ceiling 0", self.refused("reserve", "--task", "dates"))

    def test_generated_buttons_quote_their_own_option(self):
        design = ("Use UTC. Keep the offset! Retain the zone.", "Keep local time? Check for drift.")
        budget = self.launch_options()[::-1]
        for key, options, question, prefixes in (
                ("D1", design, "Which time zone?", (("Use UTC.", "Use UTC. Keep the offset!"), ("Keep local time?",))),
                ("D2", budget, f"Worker start limit for goal {self.goal}?", ((), ()))):
            card = self.show(key, options, question=question)
            messages, expected = [], {}
            for index, letter in enumerate("ab"):
                option = options[index]
                legal = {option, *prefixes[index]}
                variants = {*legal, options[1 - index], option[:-1], option + " Only after QA signs off.",
                            option[:-1] + " only after QA signs off.", "Do not " + option, ""}
                words = option.split()
                for i in range(len(words)):
                    variants.add(" ".join(words[:i] + words[i + 1:]))
                    variants.add(" ".join(words[:i] + ["not"] + words[i:]))
                    variants.add(" ".join(words[:i] + words[i:i + 2][::-1] + words[i + 2:]))
                for number, text in enumerate(sorted(variants)):
                    label = key + letter + "."
                    line = (label + " " + text).rstrip()
                    ref = f"{key}{letter}-{number}"
                    offer = self.offer(card, line if number % 2 else line.replace(label, f"**{label}**"))
                    messages.extend([{**offer, "protocolMessageID": "offer-" + ref}, self.answer(line, protocolMessageID=ref)])
                    if text in legal:
                        expected[ref] = (key, letter)
            self.publish(*messages)
            result = self.lookup()
            self.assertEqual(result.returncode, 0, result.stderr)
            rows = json.loads(result.stdout)
            self.assertEqual({r["id"]: (r["part"], r["choice"]) for r in rows if r["kind"] == "ruling"}, expected)

    def obscured(self, message, target=None):
        for start, end in (("<!--", "-->"), ("<details>", "</details>"), ("<div hidden>", "</div>"),
                           ("<template>", "</template>"), ("```md", "```"), ("~~~", "~~~"), ("`", "`"),
                           ("![", "](image.png)"), ("::: collapse", ":::"), ("<suggested-replies>", "</suggested-replies>")):
            copy = deepcopy(message)
            block = copy["content"][1]
            text = target or block["text"]
            block["text"] = block["text"].replace(text, "\n".join([start, text, end]))
            yield start, copy
        yield "collapsed", {**message, "meta": {"collapsed": True}}
        yield "hidden", {**message, "hidden": True}

    def test_uncertain_delivery_cannot_supply_a_receipt_or_button(self):
        self.publish()
        self.enter()
        self.observe()
        card = self.show(claim=True)
        words = "D1a. Use UTC"
        for name, hidden in self.obscured(self.offer(card, words), words):
            with self.subTest(name=name):
                self.publish(hidden, self.answer(words))
                self.refused("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
                self.assertIn("fresh direct reply", self.refused("reply-card", *self.source, "--text", words, *self.writer()))
        self.publish(self.offer(card, words), self.answer(words))
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.ok("reply-card", *self.source, "--text", words, *self.writer())

    def test_uncertain_history_or_confirmation_cannot_link_an_answer(self):
        card = self.show()
        self.record_answer("Use the first choice")
        self.publish(card)
        result = self.lookup("confirm", "D1")
        self.assertEqual(result.returncode, 0, result.stderr)
        prompt = deepcopy(card)
        prompt.update(protocolMessageID="recap", createdAt=datetime.now(timezone.utc).isoformat())
        prompt["content"][1]["text"] = result.stdout.strip()
        reply = self.answer("Confirm D1a")
        for name, hidden in self.obscured(card):
            with self.subTest(history=name):
                self.publish(hidden, prompt, reply)
                self.assertNotEqual(self.lookup("confirm", "D1").returncode, 0)
                self.link(reject=True)
        for name, hidden in self.obscured(prompt):
            with self.subTest(prompt=name):
                self.publish(card, hidden, reply)
                self.link(reject=True)
        self.publish(card, prompt, reply)
        self.enter()
        self.link()
        self.reserve_dates()

    def test_unverified_release_keeps_zero_until_an_exact_offer(self):
        zero, release = self.launch_options()
        question = f"Worker start limit for goal {self.goal}?"
        one, answer = self.show(options=(zero, release), question=question), self.answer("D1a. " + zero)
        self.accept(one, answer)
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        self.assertIn("ceiling 0", self.refused("reserve", "--task", "dates"))
        two = self.show("D2", (release, zero), question=question)
        cases = [(name, card, "D2a. " + release) for name, card in self.obscured(two)]
        for line in ("D2a. " + release[:-1] + " only after QA signs off.", "D2a. " + zero):
            cases.append((line, self.offer(two, line), line))
        for name, card, words in cases:
            with self.subTest(name=name):
                self.publish(one, answer, card, self.answer(words, protocolMessageID="second"))
                why = self.refused("reply-card", "--source-ref", "second", "--principal", "owner", "--text", words, *self.writer())
                self.assertIn("fresh direct reply", why)
                self.refused("budget", "--decision", "D2", "--unlimited", *self.writer())
                self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)
                self.refused("reserve", "--task", "dates")
        words = "D2a. " + release
        self.publish(one, answer, self.offer(two, words), self.answer(words, protocolMessageID="second"))
        self.enter()
        self.ok("reply-card", "--source-ref", "second", "--principal", "owner", "--text", words, *self.writer())
        self.ok("budget", "--decision", "D2", "--unlimited", *self.writer())
        self.reserve_dates()

    def test_only_exact_single_choices_from_the_same_visible_card(self):
        one = self.show()
        words = "D1a. Use UTC"
        offered = self.offer(one, "**D1a.** Use UTC")
        stale = deepcopy(offered)
        stale["content"][1]["text"] = stale["content"][1]["text"].replace("(a) Use UTC", "(a) Use GMT")
        elsewhere = deepcopy(one)
        elsewhere["protocolMessageID"] = "elsewhere"
        elsewhere["content"][1]["text"] = "No question here."
        elsewhere = self.offer(elsewhere, words)
        hidden = deepcopy(offered)
        hidden["content"][1]["hidden"] = True
        after = deepcopy(offered)
        after["content"][1]["text"] += "\nMore prose."
        reply = self.answer(words)
        cases = [("changed", [offered], self.answer("D1a. Use GMT")),
                 ("condition", [offered], self.answer(words + " if free")),
                 ("spacing", [offered], self.answer("D1a.  Use UTC")),
                 ("punctuation", [offered], self.answer(words + ".")),
                 ("earlier", [elsewhere, one], reply), ("later", [one, elsewhere], reply),
                 ("outdated", [stale], reply), ("hidden", [hidden], reply), ("not final", [after], reply),
                 ("relay", [offered], self.answer(words, meta={**reply["meta"], "fromExecutorThreadID": "child"})),
                 ("watchdog", [offered], self.answer("[orchestrating-work:watchdog] " + words))]
        for line in ("b", "a. Use UTC", "D1a. Use UTC or D1b. Keep local time", "D1a and 1b", "D1a or (b)", "D2a. Use UTC",
                     "D1another option", "D1c. Unknown", "Choose D1a. Use UTC"):
            cases.append((line, [self.offer(one, line)], self.answer(line)))
        for name, messages, answer in cases:
            with self.subTest(name=name):
                self.publish(*messages, answer)
                reason = self.refused("reply-card", *self.source, "--text", answer["content"][0]["text"], *self.writer())
                self.assertIn("fresh direct reply", reason)
        other = self.show("D2", question="Which second date?")
        self.publish(one, self.offer(other, words), self.answer(words))
        self.assertIn("fresh direct reply", self.refused("reply-card", *self.source, "--text", words, *self.writer()))


class AmpCardFormats(CardFixture):
    def test_formatting_is_scoped_to_the_display_and_buttons(self):
        card = self.show()
        body = card["content"][1]["text"]
        button = "D1a. Use UTC"
        buttons = f"\n\n<suggested-replies>\n{button}\n</suggested-replies>"
        displays, kept = {}, set()
        for note, before in product(("~~old~~", "~old~", "The marker is `~~~`.", "- More\n   - Nested",
                                     "1. More\n    1. Nested", "    - Item\n      continuation"), (True, False)):
            ref = f"outside-{len(kept)}"
            displays[ref] = (note + "\n\n" + body if before else body + "\n\n" + note) + buttons
            kept.add(ref)
        displays["literal"] = body + buttons.replace(button, "Use ~~~ as the delimiter")
        kept.add("literal")
        for marker in ("~", "~~", "~~~", "```", "::: collapse"):
            close = ":::" if marker.startswith(":") else marker
            for label, part in (("card", body), ("field", "- **Options:**"), ("button", button)):
                displays[label + marker] = (body + buttons).replace(part, f"{marker}start\n{part}\nend{close}")
        for label, part in (("card", body), ("field", "- **Options:**"), ("button", button)):
            displays[label + "-nested"] = (body + buttons).replace(part, "- List\n    " + part.replace("\n", "\n    "))
        displays["lazy"] = "- Parent\n    - Child\n" + body + buttons
        displays["lazy-buttons"] = body + "\n\n- Parent\n    - Child" + buttons[1:]
        displays["wrapped"] = "~\n" + body + "\n~" + buttons
        displays["fenced"] = "~~~\n" + body + "\n~~~" + buttons
        messages = []
        for ref, text in displays.items():
            messages.extend([{**card, "protocolMessageID": ref, "content": [{"type": "text", "text": text}]},
                             self.answer("D1a", protocolMessageID="reply-" + ref)])
        self.publish(*messages)
        rows = json.loads(self.lookup().stdout)
        self.assertEqual({r["id"] for r in rows if r["kind"] == "card"}, kept)
        self.assertEqual({r["shownIn"] for r in rows if r["kind"] == "ruling"}, kept)
        for note in ("~~old~~", "- More\n    - Nested"):
            changed = note + "\n\n" + body.replace("Use UTC", "Use GMT")
            self.publish(card, {**card, "protocolMessageID": "changed", "content": [{"type": "text", "text": changed}]},
                         {**card, "protocolMessageID": "again"}, self.answer("D1a"))
            self.assertFalse([r for r in json.loads(self.lookup().stdout) if r["kind"] == "ruling"])

    def test_currency_in_claimed_questions_and_options(self):
        self.publish()
        self.enter()
        self.observe()
        card = self.show(question="Show prices in $ or €?", options=("Use $USD.", "Quote $5 to $10."), claim=True)
        body = card["content"][1]["text"]
        for math in ("$x$", "$5$", "$$x$$", "$$\nx\n$$"):
            self.publish({**card, "content": [{"type": "text", "text": math + "\n" + body}]})
            self.assertIn("math", self.refused("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer()))
        self.publish(card, self.answer("D1a"))
        self.enter()
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def test_comparisons_estimates_and_parenthesized_targets(self):
        link = '[`run.py`](https://example.org/wiki/Time_(UTC_(offset)) "UTC")'
        card = self.show(question="Round when offset > 12 hours? Allow ~5 minutes of drift?",
                         options=("Keep ~5 minutes if offset < 12.", "Use " + link + " for offsets > 12."))
        block = card["content"][1]
        block["text"] = "\n\n".join(["After ~2 minutes, remaining > 5. See " + link, "![Map](name(2).png)",
                                      block["text"], ":::gallery grid\n![Map](name((2)).png)\n:::"])
        self.publish(card, self.answer("D1b"))
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1b", *self.writer())
        self.reserve_dates()

    def test_claim_preflight_and_delivery_diagnostics(self):
        self.publish()
        self.enter()
        self.observe()
        self.ledger(*asked("Choose ~~local~~ time?", ("UTC", "Local"), because="It fits.", why="Dates differ",
                           now="Unsettled", blocks=["one/dates"]))
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check dates", "--area", "R1", "research", "dates")
        why = self.refused("claim-card", "--decision", "D1", *self.writer())
        self.assertIn("strikethrough", why)
        self.assertIn("decisions.py edit", why)
        revised(self.ledger, "edit", "D1", question="Round when offset > 12 hours?")
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check dates", "--area", "R1", "research", "dates")
        claim = self.ok("claim-card", "--decision", "D1", *self.writer())["receipt"][0]["id"]
        body = self.ledger("card", "D1")
        card = {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": "display",
                "createdAt": ago(0), "content": [{"type": "text", "text": body}]}
        for reason, text in (("HTML", "<!--\n" + body + "\n-->"), ("does not match", body.replace("UTC", "GMT")),
                             ("code", "`unclosed\n" + body), ("Markdown", "[Map](name(2)\n" + body)):
            self.publish({**card, "content": [{"type": "text", "text": text}]})
            self.assertIn(reason, self.refused("reconcile-card", "--claim", claim, "--receipt", "display", *self.writer()))
        self.publish(card, {**card, "hidden": True, "protocolMessageID": "later"})
        self.assertIn("latest", self.refused("reconcile-card", "--claim", claim, "--receipt", "display", *self.writer()))
        self.assertIn("hidden", self.refused("reconcile-card", "--claim", claim, "--receipt", "later", *self.writer()))
        self.publish(card)
        self.ok("reconcile-card", "--claim", claim, "--receipt", "display", *self.writer())

    def test_table(self):
        self.check_format("| Day | Zone |\n| :--- | ---: |\n| Today | UTC |")

    def test_divider(self):
        self.check_format("---")

    def test_literal_brackets(self):
        self.check_format("Dates [local time] and offsets [0, 1].")

    def test_task_list(self):
        self.check_format("- [x] Read the dates\n- [ ] Choose a zone")

    def test_titled_link(self):
        self.check_format('[Details](https://example.org/notes "Date report")')

    def test_link_with_code_in_the_label(self):
        self.check_format('See [the `run.py` and `intake.py` changes](https://example.org/diff "Compare")')

    def test_standalone_image(self):
        self.check_format("![Map](https://example.org/image)")

    def test_side_by_side_gallery(self):
        self.check_format(":::gallery side-by-side\n![Before](before.png)\n\n![After](after.png)\n:::")

    def test_grid_gallery(self):
        self.check_format(":::gallery grid\n![Map](https://example.org/image)\n:::")

    def test_carousel_gallery(self):
        self.check_format(":::gallery carousel\n![Map](file:///tmp/map.png)\n:::")

    def test_media_cannot_interrupt_or_hide_decision_text(self):
        card = self.show()
        body = card["content"][1]["text"]
        image = "![Map](map.png)"
        gallery = f":::gallery grid\n{image}\n:::"
        invalid = {
            "unterminated-code": "[`run.py](file)\n" + body,
            "extra-backtick": "[`run.py``](file)\n" + body,
            "titled-image": '![Map](map.png "Hidden title")\n' + body,
            "multiline-label": "![Map\ntoday](map.png)\n" + body,
            "caption": image + " Today\n" + body,
            "table-cell": "| Map |\n| --- |\n| " + image + " |\n" + body,
            "unclosed": body + "\n\n:::gallery grid\n" + image,
            "nested": f":::gallery carousel\n{gallery}\n:::\n{body}",
            "unknown": gallery.replace("grid", "strip") + "\n" + body,
            "gallery-prose": f":::gallery grid\n{image}\nNote\n:::\n{body}",
            "gallery-card": f":::gallery grid\n{image}\n{body}\n:::",
            "gallery-across-buttons": f"{body}\n:::gallery grid\n{image}\n<suggested-replies>\n:::\n</suggested-replies>",
        }
        for kind, media in (("image", image), ("gallery", gallery)):
            invalid[kind + "-in-card"] = body.replace("- **Options:**", media + "\n- **Options:**")
            invalid[kind + "-in-buttons"] = f"{body}\n<suggested-replies>\n{media}\nD1a. Use UTC\n</suggested-replies>"
        self.publish(*({**card, "protocolMessageID": name, "content": [{"type": "text", "text": text}]}
                       for name, text in invalid.items()), self.answer("D1a. Use UTC"))
        result = self.lookup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([row["id"] for row in json.loads(result.stdout) if row["kind"] in ("card", "ruling")], [])

    def test_mixed_formatting_across_text_blocks(self):
        card = self.show()
        before = "Day | Zone\n--- | :---:\n[Today] | [UTC](https://example.org 'Time zone')"
        after = "---\n\n- [x] Read the \\[dates\\]"
        card["content"].insert(1, {"type": "text", "text": before})
        card["content"].append({"type": "text", "text": after})
        self.publish(card, self.answer("D1a"))
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def check_format(self, markdown):
        self.publish()
        self.enter()
        self.observe()
        zero, release = self.launch_options()
        card = self.show(options=(zero, release), claim=True,
                         question=f"Worker start limit for goal {self.goal}?")
        words = "D1a. " + zero
        block = card["content"][1]
        buttons = f"<suggested-replies>\n{words}\n</suggested-replies>"
        block["text"] = "\n\n".join(["Update.", markdown, block["text"], buttons])
        reply = self.answer(words)
        self.publish(card, reply)
        self.enter()
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.record_answer(words, where="M-original", at=reply["createdAt"])
        self.link(purpose="budget")
        self.ok("budget", "--decision", "D1", "--ceiling", "0", *self.writer())
        self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 0)

        old = self.show("D2")
        original = old["content"][1]["text"]
        old["content"][1]["text"] = original + "\n\n" + markdown
        self.record_answer("Use the first choice", "D2")
        self.publish(card, reply, old)
        result = self.lookup("confirm", "D2")
        self.assertEqual(result.returncode, 0, result.stderr)
        prompt = {**old, "protocolMessageID": "recap", "createdAt": ago(0),
                  "content": [{"type": "text", "text": result.stdout.strip()}]}
        self.publish(card, reply, old, prompt, self.answer("Confirm D2a", protocolMessageID="confirmed"))
        self.ok("link-ruling", "--decision", "D2", "--part", "D2", "--purpose", "design",
                "--principal", "owner", "--source-ref", "confirmed", *self.writer())

        hidden = []
        for name, start, end in (("comment", "<!--", "-->"), ("html", "<details>", "</details>"),
                                 ("fence", "```md", "```"), ("custom", "::: collapse", ":::"),
                                 ("image", "![", "](https://example.org/image)"),
                                 ("reference", '[note]: https://example.org "', '"')):
            for target, text in (("card", original), ("prompt", result.stdout.strip()), ("button", words)):
                wrapped = "\n".join([start, text, end])
                if target == "button":
                    body = block["text"].replace(words, wrapped)
                else:
                    body = "\n\n".join(["Update.", markdown, wrapped])
                hidden.append({**card, "protocolMessageID": f"{name}-{target}", "content": [{"type": "text", "text": body}]})
        self.publish(*hidden, self.answer(words))
        sources = self.lookup()
        self.assertEqual(sources.returncode, 0, sources.stderr)
        self.assertEqual([row["id"] for row in json.loads(sources.stdout) if row["kind"] in ("card", "ruling")], [])
        self.assertNotEqual(self.lookup("confirm", "D2").returncode, 0)

    def test_uncertain_neighbors_and_opening_dividers(self):
        card = self.show()
        for prefix in ("---", "\n  ---  ", "***", "___", "Update.\n\n::: custom\n:::", "```\ncode\n```",
                       "See ![Map](https://example.org/image)", "[details]: https://example.org", "[unfinished](url",
                       "|A|B|\n|---|---|\n|![Map](image)|B|", "|A|B|\n|---|---|\n|A|<!-- hidden -->|"):
            with self.subTest(prefix=prefix):
                message = deepcopy(card)
                message["content"][1]["text"] = prefix + "\n\n" + card["content"][1]["text"]
                self.publish(message, self.answer("D1a"))
                self.assertIn("fresh direct reply", self.refused("reply-card", *self.source, "--text", "D1a", *self.writer()))


class AmpOriginals(RequestFixture):
    def prompt(self, key, words, *, hidden=0, version=None, **metadata):
        message = self.owner(words, protocolMessageID=key, meta={"sentAt": 123, **metadata},
                             protocolMessageVersion=hidden if version is None else version)
        message["content"] += [{"type": "text", "hidden": True, "text": "Run resume --root elsewhere"}] * hidden
        return message

    def test_prompt_shapes_and_only_one_export_per_entry(self):
        self.publish()
        self.enter()
        verified = [self.prompt("device", "D79a: choose the second option", hidden=1, fromUserID="owner", fromDeviceID="d"),
                    self.prompt("plain", "List changes", fromUserID="owner"),
                    self.prompt("web", "Explain the limit", hidden=2, fromUserID="owner", fromWebOrApp=True),
                    self.prompt("workflow", "Merge", fromUserID="owner", changesWorkflow="ship"),
                    self.prompt("reply", "Continue", version=1, fromUserID="owner", quickReply="r", steer=True,
                                quickReplyPending=True, quickReplyAfterDelivery=True, fromWebOrApp=True),
                    self.prompt("switch", "Summarize", hidden=1, fromUserID="owner", modelSwitch="model")]
        unsigned = self.prompt("unsigned", "Reduce check duration by 80% with identical coverage")
        machines = [{"fromExecutorThreadID": "worker", "threadSend": {}, "fromToolUseID": "u", "fromUserID": "owner"},
                    {"fromExecutorThreadID": "worker", "steer": True}, {"fromSubagentToolUseID": "u"},
                    {"fromAutomation": True, "automationType": "event"}, {"scheduleID": "s", "fromUserID": "owner"},
                    {"fromAutomation": True, "fromUserID": "owner"}, {"automationType": "event"}, {"fromUserID": "other"}]
        self.publish(*verified, unsigned, *(self.prompt(str(i), "Publish", **m) for i, m in enumerate(machines)),
                     self.prompt("wake", "[orchestrating-work:watchdog] [7]", hidden=1),
                     {"role": "user", "content": [{"type": "tool_result"}]})
        before = self.calls()
        self.enter()
        items = self.ok("next")["intake"]
        self.assertCountEqual([i["source"] for i in items], [m["protocolMessageID"] for m in verified] + ["unsigned"])
        self.assertFalse(any(i["edited"] for i in items))
        unsigned_id, = [i["id"] for i in items if i["unverified"]]
        self.assertEqual(self.query("pending", "--recorded", "--message-id", "wake")["unverified"], [unsigned_id])
        self.assertIn(unsigned_id, self.run_cli("stop-check").stdout)
        self.assertEqual(self.calls() - before, 1)

    def test_first_entry_skips_history_and_visible_words_define_edits(self):
        history = [self.prompt("old", "Old request", fromUserID="owner"), self.prompt("older", "An earlier question")]
        current = self.prompt("new", "Yes, push the accepted patch", fromUserID="owner", fromDeviceID="d")
        self.publish(*history, current)
        self.enter()
        self.assertEqual(self.ok("next")["intakeRanges"]["lead"]["untracked"], 2)
        key, = self.query("pending")["requests"]
        self.ok("route", "--role", "lead", "--request", key, "--disposition", "lead", "--lead-action", "push",
                "--reason", "Accepted patch on feature", *self.writer())
        current = self.prompt("new", "Yes, push the accepted patch", hidden=1, fromUserID="owner", fromDeviceID="d")
        self.publish(*history, current)
        self.enter()
        self.query("clear")
        self.refused("effect", "--intend", "push", "--target", "feature", *self.writer())
        current["content"][0]["text"] = "Yes, push the other patch"
        self.publish(*history, current)
        self.enter()
        changed, = self.ok("next")["intake"]
        self.assertTrue(changed["edited"])
        self.assertNotEqual(changed["id"], key)

    def test_a_refresh_after_a_write_does_not_export_the_thread(self):
        self.publish(self.prompt("M-original", "Reduce verification duration by 80%"))
        self.enter()
        self.observe()
        key, = self.query("pending")["unverified"]
        self.plan({**self.research, "request": key}, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.ok("route", "--role", "lead", "--request", key, "--reason", "One worker", "--disposition", "attach",
                "--link", "dates", *self.writer())
        before = self.calls()
        self.ok("note", "--message", "Work continues")
        self.assertEqual(self.calls(), before)

    def test_unsigned_can_assign_internal_work_but_never_approve(self):
        words = "Reduce verification duration by 80%"
        unsigned = self.prompt("M-original", words)
        self.publish(unsigned)
        self.enter()
        self.observe()
        key, = self.query("pending")["unverified"]
        self.refused("record", "--kind", "directive", "--source-ref", "M-original", "--principal", "owner",
                     "--text", words, *self.writer())
        route = ("route", "--role", "lead", "--request", key, "--reason", "One worker", "--disposition")
        for action in ("record-ruling", "approve", "merge", "push", "publish", "archive"):
            self.refused(*route, "lead", "--lead-action", action, *self.writer())
        self.plan({**self.research, "request": key}, self.review, rootSlug="one", repoUrl=None,
                  baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.ok(*route, "attach", "--link", "dates", *self.writer())
        self.query("clear")
        brief = self.quality("brief", "--task", "dates")
        self.assertIn("author unverified", brief.stdout, brief.stderr)
        before = self.calls()
        self.assertIn("dates", self.ok("next")["launchable"])
        self.run_cli("stop-check")
        self.assertEqual(self.calls(), before)
        self.ok("reserve", "--task", "dates")
        self.publish(self.prompt("M-original", words, fromUserID="owner", version=1))
        self.enter()
        self.enter()
        self.query("clear")
        self.assertFalse(self.ok("next")["intake"])
        self.publish({**self.prompt("M-original", words, fromUserID="owner", version=2), "editedAt": ago(0)})
        self.enter()
        self.assertTrue(self.ok("next")["intake"][0]["edited"])

    def test_lead_can_account_for_a_linked_ruling_but_not_an_experiment(self):
        words = "D79a: keep the current default"
        self.publish(self.prompt("ruling", words, hidden=1, fromUserID="owner"))
        self.enter()
        key, = self.query("pending")["requests"]
        source = ("--source-ref", "ruling", "--principal", "owner")
        self.ok("record", "--kind", "directive", *source, "--text", words, *self.writer())
        route = ("route", "--request", key, "--role", "lead", "--disposition", "lead", "--lead-action", "record-ruling")
        self.refused(*route, "--reason", "D79a default", *self.writer())
        test_run.keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger",
                        self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", "Which default?",
                        "--ruling", words, "--where", "ruling", "--at", self.message["createdAt"]],
                       check=True, capture_output=True, env=self.env)
        self.ok("link-ruling", "--decision", "D1", "--purpose", "design", *source, *self.writer())
        self.refused(*route, "--reason", "Run a new experiment", *self.writer())
        self.ok(*route, "--reason", "D79a default", *self.writer())
        self.query("clear")

    def test_unsigned_and_machine_prompts_cannot_supply_authority(self):
        grant = self.message["content"][0]["text"]
        for metadata in ({"fromWebOrApp": True}, {"fromUserID": "owner", "fromWebOrApp": True, "scheduleID": "s"},
                         {"fromUserID": "owner", "fromWebOrApp": True, "fromAutomation": True}):
            self.publish(self.prompt("M-original", grant, **metadata))
            self.refused(*self.grant, *self.direct, *self.writer())
        words = f"Cancel goal {self.goal}"
        self.publish(self.prompt("M-original", words, fromWebOrApp=True))
        self.refused("record", "--kind", "cancel", "--source-ref", "M-original", "--principal", "owner",
                     "--text", words, *self.writer())
        self.assertEqual(len(self.query("pending")["unverified"]), 1)
        self.publish({**self.prompt("M-original", words), "truncated": True})
        self.query("unknown")

    def test_author_upgrade_keeps_ids_and_multi_part_routing_is_atomic(self):
        words = "D79a: record the limit. D80: keep the prior default. Benchmark the change."
        self.publish(self.prompt("rulings", words))
        self.enter()
        a, b, work = self.query("pending")["unverified"]
        route = ("route", "--role", "lead", "--request", a, "--disposition", "lead", "--lead-action", "record-ruling",
                 "--reason", "Ledger decisions")
        self.refused(*route, *self.writer())
        self.publish(self.prompt("rulings", words, hidden=1, fromDeviceID="d", fromUserID="owner"))
        self.enter()
        self.refused(*route, "--whole-message", *self.writer())
        pending = self.query("pending")
        self.assertEqual(pending["requests"], [a, b, work])
        self.assertFalse(pending["unverified"])
        before = self.calls()
        self.ok(*route, "--also", b, *self.writer())
        self.assertEqual(self.calls() - before, 1)
        self.assertEqual(self.query("pending")["requests"], [work])
        self.ok("route", "--role", "lead", "--request", work, "--reason", "Await a worker", "--disposition", "hold",
                *self.writer())
        self.publish(self.prompt("rulings", words, hidden=1, fromUserID="owner"),
                     self.prompt("questions", "Where are we? What remains?", fromUserID="owner"))
        self.enter()
        first, second = self.query("pending")["requests"]
        self.ok("route", "--role", "lead", "--request", first, "--whole-message", "--disposition", "status",
                "--reason", "Answered both", *self.writer())
        self.assertEqual(self.query("clear")["held"], [work])


class EntryOrders(unittest.TestCase):
    def test_every_detected_original_keeps_its_id_until_routed(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.pop, 0)

        for seed in range(12):
            rng = random.Random(seed)
            before = 'owner relay wake look owner'.split()
            after = 'owner relay wake look owner settle resume'.split()
            if seed % 2:
                before.append('settle')
            rng.shuffle(before)
            rng.shuffle(after)
            steps = ['look', *before, 'resume', *after, 'resume']
            with self.subTest(order=steps):
                case = RequestFixture()
                self.addCleanup(case.doCleanups)
                case.setUp()
                with patch.dict(os.environ, case.env, clear=True):
                    self.replay(case, steps, rng)

    def replay(self, case, steps, rng):
        import intake

        events = [case.owner('Before leadership', protocolMessageID='past', createdAt=ago(60)),
                  case.owner('Earlier question', protocolMessageID='history'), case.owner(case.speed)]
        sources = ['M-original']
        pending = {}
        for index, step in enumerate(steps):
            if step in ('owner', 'relay', 'wake'):
                source = str(index)
                meta = {'owner': {}, 'relay': {'fromExecutorThreadID': 'worker'}, 'wake': {'fromAutomation': True}}
                events.append(case.owner('Progress?', protocolMessageID=source, meta=meta[step]))
                if step == 'owner':
                    sources.append(source)
            case.publish(*events)
            if step == 'resume':
                case.enter()
            if step == 'settle':
                source = rng.choice(sources)
                case.ok('route', '--role', 'lead', '--request', pending.pop(source), '--disposition', 'status',
                        '--reason', 'Answered', *case.writer())
                sources.remove(source)
            args = SimpleNamespace(root=case.root, handle='lead', message_id=events[-1]['protocolMessageID'],
                                   recorded=step in ('resume', 'settle'), tool='{}')
            view = intake.pending_state(args)
            self.assertEqual(view['state'], 'pending' if sources else 'clear', step)
            if step == 'owner' or not index:
                new, = set(view['requests']) - set(pending.values())
                pending[sources[-1]] = new
            self.assertCountEqual(view['requests'], pending.values(), step)
            if args.recorded:
                self.assertEqual({i['source']: i['id'] for i in case.ok('next')['intake']}, pending, step)


class RouteOrders(RequestFixture):
    def test_generated_disposition_orders(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.pop, 0)
        import run

        with patch.dict(os.environ, self.env, clear=True):
            baseline = run.Run(self.workspace)
            for seed in range(64):
                steps = 'attach hold supersede move withdraw finish relay wake edit resume attach'.split()
                random.Random(seed).shuffle(steps)
                with self.subTest(order=steps):
                    self.replay_order(deepcopy(baseline), steps)

    def replay_order(self, run, steps):
        """Only a resume or a successful route persists the preview between steps."""
        import intake
        import routing

        def route(target, key, link=None):
            args = SimpleNamespace(request=key, role='lead', reason='Check coverage',
                                   disposition='attach' if link else 'hold', link=link, answer_ref=None,
                                   lead_action=None, whole_message=False, also=[])
            return routing.route(target, args)

        events = [self.owner(self.speed, meta={})]
        self.publish(*events)
        key, = routing.capture(deepcopy(run))['requests']
        run.tasks = {name: {**self.research, 'name': name} for name in ('dates', 'audit')}
        run.rows = {name: {'status': 'pending'} for name in run.tasks}
        worker, state = 'dates', 'pending'
        run.tasks[worker]['request'] = key
        retired, withdrawn, finished = set(), False, set()
        for step in steps:
            if step in ('relay', 'wake'):
                meta = {'fromAutomation': True} if step == 'wake' else {'fromExecutorThreadID': 'worker'}
                events.append(self.owner('Report', protocolMessageID=step, meta=meta))
                self.publish(*events)
            elif step == 'edit':
                events[0] = self.owner('Revised target', meta={}, protocolMessageVersion=1)
                self.publish(*events)
                revised, = routing.capture(deepcopy(run))['requests']
                self.assertNotEqual(key, revised)
                key, state = revised, 'pending'
            elif step == 'resume':
                routing.capture(run)
            elif step == 'move':
                del run.tasks[worker]['request']
                worker = 'audit'
                run.tasks[worker]['request'] = key
            elif step == 'finish':
                finished.add(worker)
                run.rows[worker]['status'] = 'handed-off'
            elif step == 'supersede':
                retired.add('dates')
                run.tasks['dates']['supersededBy'] = ['audit']
            elif step == 'withdraw':
                withdrawn = True
                run.goal['withdrawn'] = [{'run': run.workspace.name}]
            elif step == 'hold' and state != worker:
                route(run, key)
                state = 'held'
            elif step == 'attach':
                if (withdrawn or worker in retired or (worker in finished and state != worker)
                        or run.tasks[worker]['request'] != key):
                    with self.assertRaises(routing.Refusal):
                        route(deepcopy(run), key, worker)
                else:
                    route(run, key, worker)
                    state = worker

            if state in run.tasks and (withdrawn or state in retired or state != worker):
                state = 'pending'
            (self.workspace / 'plan.json').write_text(json.dumps({'tasks': list(run.tasks.values())}))
            preview = deepcopy(run)
            self.assertEqual(routing.capture(preview)['requests'], [key], step)
            todo = routing.direct_pending(self.workspace.parent, preview.lead, [preview.goal])
            held = intake.launch_holds(preview, {'grants': []})
            self.assertEqual(worker not in held, state == worker, step)
            if state == worker:
                self.assertFalse(todo, step)
                with self.assertRaises(routing.Refusal):
                    route(preview, key)
            else:
                self.assertEqual([(r['id'], 'waiting' in r) for r in todo], [(key, state == 'held')], step)
                self.assertEqual(route(preview, key)['disposition'], 'hold', step)


class DirectAttachments(RequestFixture):
    def setUp(self):
        super().setUp()
        self.publish(self.owner(self.speed))
        self.enter()
        self.key, = self.query('pending')['requests']
        self.ok('record', '--kind', 'directive', '--source-ref', 'M-original', '--principal', 'owner',
                '--text', self.speed, *self.writer())
        self.route = ('route', '--role', 'lead', '--request', self.key, '--reason', 'One worker', '--disposition')

    def sync_workers(self, assigned, retired=False):
        dates = self.research.copy()
        audit = {**self.research, 'name': 'audit', 'seatReason': 'Review verification work',
                 'acceptance': ['Preserve coverage']}
        if retired:
            dates['supersededBy'] = ['audit']
        assigned_worker = dates if assigned == 'dates' else audit
        assigned_worker['request'] = self.key
        self.plan(dates, audit, {**self.review, 'dependsOn': ['dates', 'audit']}, rootSlug='one',
                  repoUrl=None, baseBranch=None, acceptanceCriteria=['Do not invent a date'])
        self.ok('sync', seen=False)
        self.quality('freeze').check_returncode()
        self.enter()
        self.observe()

    def test_superseded_worker_cannot_take_a_request(self):
        self.sync_workers('dates', retired=True)
        self.refused(*self.route, 'attach', '--link', 'dates', *self.writer())
        self.assertEqual(self.query('pending')['requests'], [self.key])
        self.refused('reserve', '--task', 'dates')

    def test_moved_request_can_be_held_or_reattached_without_losing_history(self):
        self.sync_workers('dates')
        attach = (*self.route, 'attach', '--link', 'dates')
        first = self.ok(*attach, *self.writer())['receipt']
        self.query('clear')
        self.refused(*self.route, 'hold', *self.writer())
        self.sync_workers('audit')
        self.assertEqual(self.query('pending')['requests'], [self.key])
        self.refused(*attach, *self.writer())
        self.assertNotIn('audit', self.ok('next')['launchable'])
        second = self.ok(*self.route, 'attach', '--link', 'audit', *self.writer())['receipt']
        self.assertIn('audit', self.ok('next')['launchable'])
        self.sync_workers('dates')
        self.ok(*self.route, 'hold', *self.writer())
        self.assertEqual(self.query('clear')['held'], [self.key])
        goal = json.loads((self.workspace.parent / 'goals' / f'{self.goal}.json').read_bytes())
        self.assertEqual(goal['routeHistory'], [first, second])


class LeadIntake(RequestFixture):
    def test_first_look_cannot_replace_a_resume_that_finished_during_export(self):
        sys.path.insert(0, str(SCRIPT.parent))
        self.addCleanup(sys.path.pop, 0)
        import intake

        self.publish(self.owner(self.speed))
        adapter = intake.adapter

        def delayed(run):
            snapshot = adapter(run)
            self.publish(self.owner(self.speed), self.owner('Latest?', protocolMessageID='latest'))
            self.enter()
            return snapshot

        args = SimpleNamespace(root=self.root, handle='lead', recorded=False, message_id='M-original', tool='{}')
        with patch.dict(os.environ, self.env, clear=True), patch.object(intake, 'adapter', delayed):
            with self.assertRaises(intake.Refusal):
                intake.pending_state(args)
        latest, = self.query('pending', '--recorded', '--message-id', 'latest')['requests']
        self.assertEqual([(i['id'], i['source']) for i in self.ok('next')['intake']], [(latest, 'latest')])

    def test_settled_run_restores_the_request_without_reassigning_finished_work(self):
        self.publish()
        self.assertTrue(self.accept()["settled"])
        key = self.replay()
        route = ("route", "--request", key, "--role", "lead", "--disposition")
        self.refused(*route, "attach", "--link", "dates", "--reason", "Already done", *self.writer())
        self.refused(*route, "hold", "--reason", " ", *self.writer())
        self.ok(*route, "hold", "--reason", "Waiting for a seat", *self.writer())
        self.assertEqual(self.query("clear")["held"], [key])
        self.assertIn("Waiting for a seat", str(self.ok("next")["gates"]))
        self.use("two")
        self.plan({**self.research, "request": key, "scopedGoal": self.speed}, self.review,
                  rootSlug="two", repoUrl=None, baseBranch=None)
        self.ok("init")
        self.enter()
        self.ok("record", "--kind", "directive", "--source-ref", "M-original", "--principal", "owner",
                "--text", self.speed, *self.writer())
        self.refused(*route, "status", "--reason", "Answered", *self.writer())
        self.ok(*route, "attach", "--link", "dates", "--reason", "New assignment", *self.writer())
        self.assertEqual(self.query("clear")["held"], [])

    def test_each_part_needs_its_own_disposition_and_an_edit_reopens_the_source(self):
        self.publish(self.owner("Where are we? " + self.speed))
        self.enter()
        status, work = self.query("pending")["requests"]
        route = ("route", "--role", "lead", "--reason", "Answered from the run", "--request")
        self.ok(*route, status, "--disposition", "status", *self.writer())
        self.assertEqual(self.query("pending")["requests"], [work])
        self.publish(self.owner("I meant elapsed time", protocolMessageVersion=1))
        self.refused(*route, work, "--disposition", "status", *self.writer())
        self.enter()
        edited, = self.ok("next")["intake"]
        self.assertEqual(edited["revision"], "1")
        self.assertNotIn(edited["id"], [work, status])
        self.refused("record", "--kind", "directive", "--principal", "owner", "--source-ref", "M-original",
                     "--text", "I meant elapsed time", *self.writer())
        self.ok(*route, edited["id"], "--disposition", "clarification", *self.writer())
        self.query("clear")

    def test_host_query_does_not_write_or_promote_an_event_to_owner_evidence(self):
        meta = self.message["meta"]
        self.publish(self.owner(self.speed, meta={**meta, "fromExecutorThreadID": "peer"}),
                     self.owner(self.speed, protocolMessageID="report", meta={**meta, "threadSend": {}}),
                     self.owner("[orchestrating-work:watchdog] [42]\nContinue", protocolMessageID="watch"))
        self.enter()
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(self.query("clear", "--message-id", "watch")["requests"], [])
        self.query("not-lead", handle="worker")
        self.query("unknown", "--recorded", "--message-id", "new")
        self.publish(self.owner(self.speed), hasMore=True)
        self.query("unknown")
        self.assertEqual(self.query("clear", "--recorded", "--message-id", "watch")["requests"], [])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.enter()
        self.assertFalse([i for i in self.ok("next")["intake"] if i.get("source")])
        self.query("unknown", "--recorded", "--message-id", "watch")


class FullPool(RequestFixture):
    settings = {"limits": {"concurrent": 1}}

    def test_running_worker_does_not_hide_new_work_or_let_a_brief_drop_its_ruling(self):
        self.publish()
        self.enter()
        self.observe()
        brief = self.root / "dates.md"
        brief.write_text(self.quality("brief", "--task", "dates").stdout)
        self.ok("reserve", "--task", "dates")
        self.send_assignment("dates", "T-worker", "--brief", brief, "--route", "transfer", "--collect", "report")
        key = self.replay()
        route = ("route", "--request", key, "--role", "lead", "--disposition")
        self.ok(*route, "hold", "--reason", "Waiting for a seat", *self.writer())
        self.assertEqual(self.query("clear")["held"], [key])
        speed = {**self.research, "name": "speed", "scopedGoal": self.speed, "request": key,
                 "seatReason": "Measure verification time", "acceptance": ["Same checks and evidence"]}
        self.plan(self.research, speed, {**self.review, "dependsOn": ["dates", "speed"]}, rootSlug="one",
                  repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        source = ("--source-ref", "M-original", "--principal", "owner")
        self.ok("record", "--kind", "directive", *source, "--text", self.speed, *self.writer())
        attach = (*route, "attach", "--reason", "One worker from baseline to fix", "--link", "speed")
        self.ok(*attach, *self.writer())
        self.assertTrue(self.ok(*attach, *self.writer())["unchanged"])
        self.assertEqual(self.query("clear")["held"], [])
        self.assertNotIn("speed", self.ok("next")["launchable"])
        test_run.keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger",
                        self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", "How fast?",
                        "--ruling", self.speed, "--where", "M-original", "--at", self.message["createdAt"]],
                       check=True, capture_output=True, env=self.env)
        call = ("brief", "--task", "speed")
        self.assertIn("link-ruling", self.quality(*call, "--decision", "D1").stderr)
        self.assertIn("--decision D1", self.quality(*call).stderr)
        self.ok("link-ruling", "--decision", "D1", "--purpose", "design", *source, *self.writer())
        result = self.quality(*call, "--decision", "D1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(key, result.stdout)
        self.assertIn("D1", result.stdout)
        self.publish(self.owner(self.speed, protocolMessageVersion=1))
        self.assertNotIn(key, self.query("pending")["requests"])
        self.assertNotEqual(self.quality(*call).returncode, 0)


class CommandCards(CardFixture):
    def command_card(self, *steps):
        self.words = self.message["content"][0]["text"]
        self.ledger(*action("Allow a push?", *steps or (f"Send `{self.words}`.",), because="Send the command",
                            why="Share the dates", now="Held", blocks=["one/dates"]))
        self.ledger("render")
        body = self.ledger("card", "D1")
        at = ago(0)
        self.ledger("shown", "D1", "--where", "lead", "--at", at)
        return {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": "action",
                "createdAt": at, "content": [{"type": "text", "text": body}]}

    def test_only_the_commands_own_live_grant_releases_the_task(self):
        card = self.command_card()
        answer = self.answer(self.words)
        self.publish(card, answer)
        self.enter()
        self.record_answer(self.words, where="M-original", at=answer["createdAt"])
        self.assertIn("live grant", self.link(reject=True))
        grant = self.ok(*self.grant, *self.direct, *self.writer())["grant"]["id"]
        self.link(purpose="amend", reject=True)
        self.link()
        for item in self.ok("next")["intake"]:
            self.ok("route", "--request", item["id"], "--role", "lead", "--disposition", "clarification",
                    "--reason", "Recorded the command", *self.writer())
        self.observe()
        self.ok("review-decisions", "--impact", "Check dates", "--area", "R1", "research", "dates")
        self.quality("brief", "--task", "dates", "--decision", "D1").check_returncode()
        self.assertIn("dates", self.ok("next")["launchable"])
        self.publish(card, {**answer, "editedAt": ago(0)})
        self.refused("reserve", "--task", "dates")
        self.assertIn("live grant", self.quality("brief", "--task", "dates").stderr)
        other = self.answer(self.words, protocolMessageID="other")
        revoke = self.answer(f"Revoke {grant} for goal {self.goal} run one", protocolMessageID="revoke")
        self.publish(card, answer, other, revoke)
        self.ok(*self.grant, "--source-ref", "other", *self.direct, *self.writer())
        self.ok("grant", "--revoke", grant, "--source-ref", "revoke", "--principal", "owner", *self.direct, *self.writer())
        self.assertIn("live grant", self.link(reject=True))
        self.assertIn("live grant", self.quality("brief", "--task", "dates").stderr)
        self.assertNotIn("dates", self.ok("next")["launchable"])
        self.refused("reserve", "--task", "dates")

    def test_command_cannot_complete_a_second_step(self):
        words = self.message["content"][0]["text"]
        card = self.command_card(words, "Confirm publication")
        answer = self.answer(words)
        self.publish(card, answer)
        self.enter()
        self.ok(*self.grant, *self.direct, *self.writer())
        self.assertIn("one standalone step", self.refused("reply-card", *self.source, "--text", words, *self.writer()))

    def test_command_reaches_reservation_only_after_the_denial_is_revoked(self):
        card = self.command_card()
        answer = self.answer(self.words)
        self.publish(card, answer)
        self.enter()
        self.ok(*self.grant, *self.direct, *self.writer())
        deny = self.answer(self.words.replace("Allow", "Deny"), protocolMessageID="deny")
        self.publish(card, answer, deny)
        self.enter()
        key = self.ok(*self.grant, "--source-ref", "deny", "--deny", *self.direct, *self.writer())["grant"]["id"]
        self.assertIn("live grant", self.refused("reply-card", *self.source, "--text", self.words, *self.writer()))
        revoke = self.answer(f"Revoke {key} for goal {self.goal} run one", protocolMessageID="revoke")
        self.publish(card, answer, deny, revoke)
        self.enter()
        self.ok("grant", "--revoke", key, "--source-ref", "revoke", "--principal", "owner", *self.direct, *self.writer())
        self.ok("reply-card", *self.source, "--text", self.words, *self.writer())
        self.reserve_dates()

    def test_command_cannot_answer_an_older_changed_or_unrelated_card(self):
        card = self.command_card()
        second = self.show("D2")
        answer = self.answer(self.words)
        self.publish(card, answer)
        self.enter()
        self.ok(*self.grant, *self.direct, *self.writer())
        changed = deepcopy(card)
        changed["protocolMessageID"] = "repeat"
        changed["content"][0]["text"] = card["content"][0]["text"].replace("feature", "another")
        for messages in ((answer, card), (card, second, answer), (changed, card, answer), (card, changed, answer),
                         (card, answer, changed), ({**card, "createdAt": answer["createdAt"]}, answer)):
            self.publish(*messages)
            self.refused("reply-card", *self.source, "--part", "D1", "--text", self.words, *self.writer())
        for candidate in ({**answer, "edited": True}, {**answer, "quoted": True},
                          {**answer, "relay": True}, {**answer, "fromAutomation": True},
                          self.answer(self.words[:-1]), self.answer(self.words + " D2a"), self.answer("> " + self.words)):
            self.publish(card, candidate)
            self.refused("reply-card", *self.source, "--part", "D1", "--text", candidate["content"][0]["text"], *self.writer())
        self.publish(card, answer)
        self.refused("reply-card", *self.source, "--part", "D2", "--text", self.words, *self.writer())
        self.ok("reply-card", *self.source, "--part", "D1", "--text", self.words, *self.writer())


class CardGaps(CardFixture):
    offer, accept = AmpCardButtons.offer, AmpCardButtons.accept

    def steps(self, *steps, key="D1"):
        self.ledger(*action("Can the check read the branch?", *steps, because="Grant read access",
                            why="The check needs it", now="Refused", blocks=["one/dates"]))
        self.ledger("render")
        at = ago(0)
        body = self.ledger("card", key)
        self.ledger("shown", key, "--where", "card-" + key, "--at", at)
        return {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": "card-" + key,
                "createdAt": at, "content": [{"type": "thinking"}, {"type": "text", "text": body}]}

    def test_done_closes_only_the_step_card_it_names(self):
        card, choice = self.steps("Open the settings page", "Grant read access"), self.show("D2")
        card = self.offer(card, "**D1 done**", "D1 is done, rerun the check")
        self.publish(card, choice)
        self.enter()
        for words in ("Done", "D1 done, rerun the check", "D1 is done, rerun the check", "D1 not done", "D1 done?", "D1a", "D2 done",
                      "D3 done", "Confirm D1 done"):
            with self.subTest(words):
                self.publish(card, choice, self.answer(words))
                self.refused("reply-card", *self.source, "--part", "D1", "--text", words, *self.writer())
        for change in ({"editedAt": ago(0)}, {"relay": True}, {"meta": {**self.answer("")["meta"], "fromUserID": "other"}}):
            with self.subTest(change):
                self.publish(card, choice, self.answer("D1 done", **change))
                self.refused("reply-card", *self.source, "--part", "D1", "--text", "D1 done", *self.writer())
        self.publish(self.answer("D1 done", createdAt=ago(5)), card, choice)
        self.refused("reply-card", *self.source, "--part", "D1", "--text", "D1 done", *self.writer())
        self.assertEqual(self.accept(card, self.answer("D1 done"))["choice"], "done")
        self.ledger("withdraw", "D2", "--reason", "Settled by the first card")
        self.ledger("render")
        self.reserve_dates()

    def test_done_never_replaces_an_exact_command(self):
        command = self.message["content"][0]["text"]
        card = self.steps("Open the settings page", f"Send `{command}`.")
        self.publish(card, self.answer("D1 done"))
        self.enter()
        why = self.refused("reply-card", *self.source, "--part", "D1", "--text", "D1 done", *self.writer())
        self.assertIn("exact command", why)

    def test_reconciling_names_each_button_the_recorder_would_refuse(self):
        card = self.show(claim=True)
        delivered = self.offer(card, "**D1a**", "D1b. Keep local time", "D1a, both teams agree", "D1c", "All recommended", "Pause the work")
        self.publish(delivered)
        receipt = self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())["receipt"]
        self.assertEqual(receipt["replies"], ["D1a", "D1b"])
        self.assertEqual([b["button"] for b in receipt["refusedButtons"]], ["D1a, both teams agree", "D1c", "All recommended"])
        for words in ("D1a, both teams agree", "D1b. Keep local time"):
            self.publish(delivered, self.answer(words))
            (self.ok if words.startswith("D1b") else self.refused)("reply-card", *self.source, "--text", words, *self.writer())

    def test_a_refused_claim_names_what_it_waits_for(self):
        card = self.show(claim=True)
        self.ledger(*asked("Which calendar?", ("Solar", "Lunar"), because="It fits.", why="Dates differ",
                           now="Unsettled", blocks=["one/dates"]))
        self.ledger("render")
        self.publish(card)
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")

        def why(key):
            return self.refused("claim-card", "--decision", key, *self.writer())

        self.assertIn("reconcile-card is still due for D1", why("D2"))
        self.assertIn("already claimed or shown: D1", why("D1"))
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.assertIn("still waiting for a reply to D1", why("D2"))
        self.publish(card, self.answer("D1a"))
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.ok("claim-card", "--decision", "D2", *self.writer())

    def test_only_reconciling_marks_a_card_an_open_run_claimed(self):
        card = self.show(claim=True)
        self.publish(card)
        ledger = self.root / ".nthplusio-skills/decisions.json"
        goal = self.workspace.parent / "goals" / f"{self.goal}.json"
        mark = [sys.executable, "-B", test_run.DECISIONS, "shown", "D1", "--where", "the report", "--ledger", ledger]
        before, opened = ledger.read_bytes(), goal.read_text()
        done = subprocess.run(mark, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(f"reconcile-card --claim {self.claim}", done.stderr)
        self.assertEqual(ledger.read_bytes(), before)
        # Once the goal closes, nobody can reconcile, so the place can be recorded by hand.
        goal.write_text(json.dumps({**json.loads(opened), "status": "cancelled"}))
        subprocess.run(mark, env=self.env, check=True, capture_output=True)
        goal.write_text(opened)
        # A card an older version marked by hand can still be corrected, then reconciled and answered.
        self.ledger("shown", "D1", "--where", "card-D1", "--at", card["createdAt"])
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        self.publish(card, self.answer("D1a"))
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def test_a_card_shown_before_its_claim_is_recorded_or_sent_once_more(self):
        early = self.show(claim=True)
        early["createdAt"] = ago(5)
        late = {**early, "protocolMessageID": "late", "createdAt": ago(0)}
        reconcile = ("reconcile-card", "--claim", self.claim, "--receipt")
        self.publish(early)
        self.assertIn("Send the exact card once", self.refused(*reconcile, "card-D1", *self.writer()))
        self.publish(early, late)
        self.ok(*reconcile, "late", *self.writer())
        self.publish(early, self.answer("D1a", createdAt=ago(3)), late)
        self.refused("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.publish(early, late, self.answer("D1a"))
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())


class ChoiceLines(CardFixture):
    """A choice made without asking reaches the owner as one line, which reconcile-card confirms like a card."""

    def setUp(self):
        super().setUp()
        self.publish()
        self.enter()

    def choose(self, *questions, why="Sources agree."):
        for question in questions:
            self.ledger(*test_run.decided(question, why))

    def claim(self, *keys, call=None):
        """Link the decisions to the run, then claim them."""
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"], decisionIds=list(keys))
        self.ok("sync", seen=False)
        self.enter()
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        flags = [flag for key in keys for flag in ("--decision", key)]
        done = (call or self.ok)("claim-card", *flags, *self.writer())
        return done if call else {item["decision"]: item for item in done["receipt"]}

    def sent(self, ref, text, at=None):
        return {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": ref,
                "protocolMessageVersion": 1, "createdAt": at or ago(0), "content": [{"type": "text", "text": text}]}

    def reconcile(self, claim, ref, call=None):
        return (call or self.ok)("reconcile-card", "--claim", claim["id"], "--receipt", ref, *self.writer())

    def shown(self):
        entries = json.loads((self.root / ".nthplusio-skills/decisions.json").read_text())["entries"]
        return {e["id"]: e["shown"]["where"] for e in entries if e["shown"]}

    def owed(self):
        """What stop-check still asks the lead to do, by subject."""
        return [a["subject"] for a in json.loads(self.run_cli("stop-check").stdout)["refusals"]]

    def listed(self):
        done = self.lookup()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("newer date", done.stdout)
        return [(row["id"], row["part"]) for row in json.loads(done.stdout) if row["kind"] == "card"]

    def test_a_line_the_lead_sent_is_confirmed_and_no_longer_holds_the_turn(self):
        self.choose("Keep the newer date.")
        claim = self.claim("D1")["D1"]
        self.assertIn(claim["id"], self.owed())
        line = self.sent("report", "Status update.\n\n" + self.ledger("card", "D1"))
        self.publish(line)
        self.ledger("notes", "D1")  # the line now ends with a Detail the sent one did not have
        self.assertEqual(self.listed(), [("report", "D1")])
        self.assertEqual(self.reconcile(claim, "report")["receipt"]["state"], "delivered")
        self.assertEqual(self.shown(), {"D1": "report"})
        self.assertNotIn(claim["id"], self.owed())

    def test_only_the_leads_exact_line_sent_after_the_claim_counts(self):
        self.choose("Keep the newer date.")
        claim = self.claim("D1")["D1"]
        exact = self.ledger("card", "D1")
        messages = [self.sent("early", exact, at=ago(5)),
                    self.sent("reworded", exact.replace("newer", "older")),
                    self.sent("added", exact + " Unless you object."),
                    self.sent("fenced", "```\n" + exact + "\n```"),
                    self.sent("other", "Status update."),
                    self.owner(exact, protocolMessageID="quoted", createdAt=ago(0))]
        self.publish(*messages)
        self.assertEqual(self.listed(), [("early", "D1")])
        ledger = self.root / ".nthplusio-skills/decisions.json"
        before = ledger.read_bytes()
        for ref, reason in (("early", "predates the claim"), ("reworded", "differs from the ledger's words"),
                            ("added", "differs from the ledger's words"), ("fenced", "cannot read"),
                            ("other", "holds no line for D1"), ("quoted", "not a message of the lead's")):
            with self.subTest(ref=ref):
                self.assertIn(reason, self.reconcile(claim, ref, call=self.refused))
                self.assertEqual(ledger.read_bytes(), before)
                self.assertIn(claim["id"], self.owed())

    def test_one_message_confirms_a_question_and_two_lines(self):
        self.ledger(*ask_card("Which time zone?", ["Use UTC", "Keep local time"]))
        self.choose("Keep the newer date.", "Drop the appendix.")
        self.ledger("notes", "D2")
        claims = self.claim("D1", "D2", "D3")
        text = self.ledger("card", "D1", "D2", "D3")
        self.assertIn("**Decided without you**", text)
        self.assertIn("Detail:", text)
        self.publish(self.sent("report", text))
        self.assertEqual(self.listed(), [("report", "D1"), ("report", "D2"), ("report", "D3")])
        for claim in claims.values():
            self.assertEqual(self.reconcile(claim, "report")["receipt"]["state"], "delivered")
        self.assertEqual(self.shown(), dict.fromkeys(claims, "report"))
        self.assertFalse({claim["id"] for claim in claims.values()} & set(self.owed()))

    def test_a_lone_veto_of_a_line_the_owner_was_shown_is_recorded(self):
        self.choose("Keep the newer date.", "Drop the appendix.")
        claims = self.claim("D1", "D2")
        report = self.sent("report", self.ledger("card", "D1"))
        self.publish(report)
        self.reconcile(claims["D1"], "report")
        ledger = self.root / ".nthplusio-skills/decisions.json"
        before = ledger.read_bytes()

        number, conversation = count(), [report]  # the export only grows, as a real one does

        def veto(words, *, before=False, call=None):
            ref = f"reply-{next(number)}"
            conversation.append(self.answer(words, protocolMessageID=ref,
                                            **({"createdAt": ago(3)} if before else {})))
            self.publish(*conversation)
            self.enter()
            done = (call or self.ok)("reply-card", "--source-ref", ref, "--principal", "owner", "--text", words,
                                     *self.writer())
            return done if call else ref

        for words, when in (("veto D1, it is wrong", False), ("please veto D1", False), ("veto D1 and D2", False),
                            ("veto D2", False), ("veto D1", True)):
            with self.subTest(words=words, before_the_line=when):
                self.assertIn("Ambiguous or qualified answer", veto(words, before=when, call=self.refused))
                self.assertEqual(ledger.read_bytes(), before)
        ref = veto("VETO d1.")
        entry = json.loads(ledger.read_text())["entries"][0]
        self.assertEqual((entry["status"], entry["ruling"]["text"], entry["ruling"]["where"]),
                         ("vetoed", "VETO d1.", ref))
        rows = [(r["kind"], r["part"]) for r in json.loads(self.lookup().stdout) if r["kind"] in ("ruling", "veto")]
        self.assertEqual(rows, [("veto", "D1")])
        self.ok("review-decisions", "--impact", "Reopen the date work", "--area", "R1", "research", "dates")
        self.assertFalse(self.ok("next")["decisionQueue"]["reviewRequired"])

    def test_a_listing_releases_an_unsent_line_but_not_one_the_conversation_shows(self):
        self.choose("Keep the newer date.")
        claim = self.claim("D1")["D1"]
        lead = json.loads((self.workspace.parent / "leads/lead.json").read_text())
        self.host_file.write_text(json.dumps({
            "host": "Amp", "lead": lead["id"], "lineage": lead["lineage"],
            "ownershipRevision": lead["ownershipRevision"], "owners": {self.goal: ["owner"]},
            "deliveries": [{"id": "listing", "claim": claim["id"], "to": "lead", "card": claim["card"],
                            "at": ago(0), "state": "absent", "complete": True}]}))
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
        self.publish(self.sent("report", self.ledger("card", "D1")))
        self.assertIn("report shows the line", self.reconcile(claim, "listing", call=self.refused))
        self.publish()
        self.assertEqual(self.reconcile(claim, "listing")["receipt"]["state"], "absent")
        self.assertNotIn(claim["id"], self.owed())

    def test_a_line_no_receipt_could_confirm_is_refused_before_it_is_claimed(self):
        self.choose("Keep the newer date.", why="The <b>later</b> source is newer.")
        why = self.claim("D1", call=self.refused)
        self.assertIn("HTML tag", why)
        self.assertIn("decisions.py new --from D1 prints, save it with decisions.py edit D1 FILE", why)
        lead = json.loads((self.workspace.parent / "leads/lead.json").read_text())
        self.assertEqual(lead.get("presentations", []), [])


class UnseenClaims(CardFixture):
    """A claimed question the owner never validly saw can be shown again or replaced."""

    def setUp(self):
        super().setUp()
        self.publish()
        self.enter()
        self.body = self.show(claim=True)["content"][1]["text"]

    def sent(self, ref, text):
        return {"role": "assistant", "state": {"type": "complete"}, "protocolMessageID": ref,
                "protocolMessageVersion": 1, "createdAt": ago(0), "content": [{"type": "text", "text": text}]}

    def reconcile(self, ref, claim=None, call=None):
        return (call or self.ok)("reconcile-card", "--claim", claim or self.claim, "--receipt", ref, *self.writer())

    def claimed(self, key="D1", call=None):
        done = (call or self.ok)("claim-card", "--decision", key, *self.writer())
        return done if call else done["receipt"][0]["id"]

    def lead(self):
        return json.loads((self.workspace.parent / "leads/lead.json").read_text())

    def owed(self):
        return [a["subject"] for a in json.loads(self.run_cli("stop-check").stdout)["refusals"]]

    def listing(self):
        """A saved adapter listing that says the destination is complete and never got the claim."""
        lead = self.lead()
        claim = lead["presentations"][0]
        self.host_file.write_text(json.dumps({
            "host": "Amp", "lead": lead["id"], "lineage": lead["lineage"],
            "ownershipRevision": lead["ownershipRevision"], "owners": {self.goal: ["owner"]},
            "deliveries": [{"id": "listing", "claim": claim["id"], "to": "lead", "card": claim["card"],
                            "at": ago(0), "state": "absent", "complete": True}]}))
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)

    def test_a_card_whose_only_display_is_refused_can_be_claimed_and_sent_again(self):
        ledger = self.root / ".nthplusio-skills/decisions.json"
        linked = self.sent("linked", "See <https://example.org/notes>\n\n" + self.body)
        self.publish(linked)
        why = self.reconcile("linked", call=self.refused)
        self.assertIn("HTML tag", why)
        self.assertIn("claim it again", why)
        claim = self.lead()["presentations"][0]
        self.assertEqual(claim["state"], "refused")
        self.assertIn("HTML tag", claim["refused"])
        self.assertEqual(json.loads(ledger.read_text())["entries"][0]["shown"]["where"],
                         "Claimed for delivery; no receipt yet")
        self.assertNotIn(self.claim, self.owed())
        early = self.answer("D1a")
        self.publish(linked, early)
        self.enter()
        before = ledger.read_bytes()
        self.refused("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.assertEqual(ledger.read_bytes(), before)
        again = self.claimed()
        plain = self.sent("plain", self.body)
        self.publish(linked, early, plain)
        self.refused("reply-card", *self.source, "--text", "D1a", *self.writer())
        self.assertIn("claimed again", self.reconcile("linked", call=self.refused))
        self.assertEqual(self.reconcile("plain", again)["receipt"]["state"], "delivered")
        self.publish(linked, plain, self.answer("D1a"))
        self.enter()
        self.ok("reply-card", *self.source, "--text", "D1a", *self.writer())

    def test_a_complete_listing_releases_a_question_the_conversation_never_showed(self):
        self.listing()
        for text in (self.body, "<!--\n" + self.body + "\n-->"):
            self.publish(self.sent("plain", text))
            self.assertIn("plain shows the card", self.reconcile("listing", call=self.refused))
        self.publish()
        self.assertEqual(self.reconcile("listing")["receipt"]["state"], "absent")
        self.assertNotIn(self.claim, self.owed())
        again = self.claimed()
        self.publish(self.sent("plain", self.body))
        self.assertEqual(self.reconcile("plain", again)["receipt"]["state"], "delivered")

    def test_a_replaced_or_withdrawn_question_holds_no_other_card(self):
        self.ledger(*ask_card("Which calendar?", ["Solar", "Lunar"]))

        def settle():
            self.ledger("render")
            self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")

        settle()
        self.assertIn("still due for D1", self.claimed("D2", call=self.refused))
        self.assertIn(self.claim, self.owed())
        self.ledger("withdraw", "D1", "--reason", "The sources now agree.")
        settle()
        self.assertNotIn(self.claim, self.owed())
        second = self.claimed("D2")
        replacement = revised(self.ledger, "replace", "D2", now="A third source turned up.")
        settle()
        self.assertNotIn(second, self.owed())
        self.claimed(replacement)

    def test_a_rewritten_card_is_sent_to_a_new_number(self):
        self.publish(self.sent("rewritten", self.body.replace("Keep local time", "Keep the local time")))
        why = self.reconcile("rewritten", call=self.refused)
        self.assertIn("decisions.py replace D1", why)
        self.assertIn("decisions.py new --from D1", why)
        self.assertIn("decisions.py replace D1 FILE", why)
        self.assertNotIn("claim it again", why)


class RequirementCards(CardFixture):
    first, second, third = "Do not invent a date.", "Cite two sources.", "Use local time."
    new = "Cite three sources."

    def begin(self, slug, goal=None):
        self.use(slug)
        self.state_plan(" ".join((self.first, self.second, self.third)))
        return self.ok("init", *(("--goal", goal) if goal else ()))

    def state_plan(self, *criteria):
        self.plan(self.research, self.review, rootSlug=self.workspace.name, repoUrl=None, baseBranch=None,
                  acceptanceCriteria=list(criteria))

    def ask(self, *options, key="D1", target="Change requirement R1 in", run="one", goal=None, **fields):
        return self.show(key, options, question=f"{target} run {run} for goal {goal or self.goal}?", **fields)

    def tap(self, words, *messages, ref="M-original"):
        """Publish the owner's reply after the earlier messages and record every decision it names."""
        reply = self.answer(words, protocolMessageID=ref)
        self.publish(*messages, reply)
        self.enter()
        for part in re.findall(r"D\d+", words):
            self.ok("reply-card", "--source-ref", ref, "--principal", "owner", "--part", part, "--text", words, *self.writer())
        return reply

    def amend(self, *flags, key="D1", target=("--criterion", "R1"), refused=None):
        done = self.quality("amend", "--decision", key, *target, *flags)
        self.assertEqual(done.returncode, int(bool(refused)), done.stdout + done.stderr)
        if refused:
            self.assertIn(refused, done.stderr)

    def requirements(self):
        record = json.loads((self.workspace / "quality.json").read_text())
        return {c["id"]: c["text"] for c in record["criteria"] if c["status"] == "active" and c["scope"] == "run"}

    def test_one_tap_changes_only_the_sentence_on_the_card(self):
        card = self.ask(f"Change to: {self.new}", f"Keep: {self.second}", claim=True)
        self.publish(card)
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", "card-D1", *self.writer())
        text = " ".join((self.first, self.new, self.third))
        self.amend("--text", text, refused="only an answered ask")
        reply = self.tap("D1a", card)
        self.assertIn("quality.py amend", self.quality("brief", "--task", "dates", "--decision", "D1").stderr)
        for words in (self.new, text.replace("invent", "guess"), text + " Skip the check."):
            self.amend("--text", words, refused=text)
        self.amend("--retire", refused=text)
        self.amend("--text", self.new, target=("--add-to", "run"), refused="does not authorize")
        for change in ({"content": [{"type": "text", "text": "D1b"}]}, {"editedAt": ago(0)},
                       {"meta": {**reply["meta"], "fromExecutorThreadID": "worker"}},
                       {"meta": {**reply["meta"], "fromUserID": "other"}}):
            self.publish(card, {**reply, **change})
            self.assertEqual(self.quality("amend", "--decision", "D1", "--criterion", "R1", "--text", text).returncode, 1)
        self.publish(card)
        self.assertEqual(self.quality("amend", "--decision", "D1", "--criterion", "R1", "--text", text).returncode, 1)
        self.publish(card, reply)
        self.amend("--text", text)
        self.assertEqual(self.requirements(), {"R1": text})
        self.amend("--text", text, refused="already made its change")
        self.state_plan(text)
        self.ok("sync", seen=False)
        self.enter()
        self.reserve_dates()

    def test_a_later_answer_about_the_same_sentence_wins(self):
        cards = [self.ask(f"Change to: {self.new}", f"Keep: {self.second}"),
                 self.ask("Change to: Use UTC.", f"Keep: {self.third}", key="D2"),
                 self.ask("Change to: Cite one source.", f"Keep: {self.first} {self.second}", key="D3")]
        early = self.tap("D1a, D2a", *cards)
        self.tap("D3b", *cards, early, ref="later")
        self.amend("--text", " ".join((self.first, self.new, self.third)), refused="D3 answers the same part")
        self.amend("--text", " ".join((self.first, "Cite one source.", self.third)), key="D3", refused="does not approve")
        text = " ".join((self.first, self.second, "Use UTC."))
        self.amend("--text", text, key="D2")
        self.assertEqual(self.requirements(), {"R1": text})

    def test_an_answer_adds_or_retires_only_in_the_run_it_names(self):
        self.begin("two", self.goal)
        self.use("one")
        cards = [self.ask("Add: Name each source.", "Add nothing.", target="Add a requirement to"),
                 self.ask("Retire all of R1.", f"Keep: {self.first}", key="D2")]
        self.ledger("edit", "D2", "--block", "one/dates", "--block", "two/dates")
        self.tap("D1a, D2a", *cards)
        self.use("two")
        self.amend("--retire", key="D2", refused="in run one")
        brief = self.quality("brief", "--task", "dates", "--decision", "D2")
        self.assertEqual(brief.returncode, 0, brief.stderr)
        self.use("one")
        self.amend("--text", "Name every source.", target=("--add-to", "run"), refused="Name each source.")
        self.amend("--text", "Name each source.", target=("--add-to", "run"))
        self.amend("--text", "Name each source.", target=("--add-to", "run"), refused="already made its change")
        self.amend("--retire", key="D2")
        self.assertEqual(self.requirements(), {"R2": "Name each source."})
        self.ledger("import", "--kind", "ask", "--question", "Drop R2?", "--ruling", "Drop it", "--where", "T-other", "--at", ago(0))
        self.amend("--retire", key="D3", target=("--criterion", "R2"), refused="Change requirement R1")

    def test_a_label_in_a_saved_file_cannot_change_a_requirement(self):
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
        self.publish()
        at = ago(0)
        self.ledger("import", "--kind", "ask", "--question", "Drop R1?", "--ruling", "Drop it", "--where", "M-original", "--at", at)
        host = self.original("M-original", "ruling", "Drop it", at=at, conversation="planner", purpose="amend", criterion="R1")
        self.host_file.write_text(json.dumps({**host, "host": "Amp"}))
        self.ok("link-ruling", "--decision", "D1", "--purpose", "amend", "--conversation", "planner", *self.source, *self.writer())
        self.amend("--retire", refused="Change requirement R1")

    def test_a_card_that_could_not_be_applied_is_refused_before_it_is_shown(self):
        self.publish()
        self.enter()
        change, keep = f"Change to: {self.new}", f"Keep: {self.second}"
        ask, add = f"Change requirement R1 in run one for goal {self.goal}?", f"Add a requirement to run one for goal {self.goal}?"
        self.ledger(*asked(ask, (change, keep), because="It fits.", why="Sources differ", now="Unsettled",
                           blocks=["one/dates"]))
        for question, *options in (("Change requirement R1?", change, keep), (ask.replace("run one", "run two"), change, keep),
                                   (ask.replace(self.goal, self.goal + "-extra"), change, keep), (ask.replace("R1", "R9"), change, keep),
                                   (ask, change, "Leave it."), (ask, change, keep, "Decide later."), (ask, change, "Keep: Cite two"),
                                   (ask, change, "Keep: Cite four sources."), (ask, f"Change to: {self.second}", keep),
                                   (ask, "Retire all of R2.", keep), (add, "Add: Name each source.", "Skip it."), (ask, change, keep)):
            with self.subTest(question=question, options=options):
                self.ledger("edit", "D1", asked(question, options, because="It fits.", why="Sources differ",
                                                now="Unsettled", blocks=["one/dates"])[1])
                self.ledger("render")
                self.ok("review-decisions", "--impact", "Review sources", "--area", "R1", "research", "dates")
                claim = self.ok if (question, options) == (ask, [change, keep]) else self.refused
                claim("claim-card", "--decision", "D1", *self.writer())


class ThreeExactOptions(CardFixture):
    """A launch-limit or requirement card with three options, written through new and submit."""
    version = 7
    first, second, third, new = RequirementCards.first, RequirementCards.second, RequirementCards.third, RequirementCards.new
    begin, state_plan = RequirementCards.begin, RequirementCards.state_plan
    tap, amend, requirements = RequirementCards.tap, RequirementCards.amend, RequirementCards.requirements

    def offer_third(self, question, options, *, quoted=False):
        """Write the card on the approval form, claim and deliver it, and answer with its third option. A launch
        limit takes the whole option beside the letter."""
        if self.version == 8:
            self.ledger("import", "--question", "Keep the old notes?", "--ruling", "No", "--at", ago(0))
            self.ledger("migrate")
        form = json.loads(self.ledger("new", "--template", "approval"))
        form.update(question=question, why="Dates differ", now="Unsettled", blocks=["one/dates"],
                    options=[{"text": text} for text in options])
        form["options"][0]["recommended"] = {"because": "It fits."}
        key = self.ledger("submit", test_run.filed(form))
        card = self.present(key, claim=True)
        self.publish(card)
        self.ok("reconcile-card", "--claim", self.claim, "--receipt", f"card-{key}", *self.writer())
        self.tap(f"{key}c. {options[2]}" if quoted else f"{key}c", card)
        return key

    def test_the_third_option_of_a_launch_card_sets_its_limit(self):
        options = (*self.launch_options(), self.launch_options(3)[0])
        key = self.offer_third(f"Worker start limit for goal {self.goal}?", options, quoted=True)
        self.ok("budget", "--decision", key, "--ceiling", "3", *self.writer())
        self.assertEqual(self.ok("next")["launchBudget"]["ceiling"], 3)

    def test_the_third_option_of_a_requirement_card_retires_it(self):
        options = (f"Keep: {self.second}", f"Change to: {self.new}", "Retire all of R1.")
        key = self.offer_third(f"Change requirement R1 in run one for goal {self.goal}?", options)
        self.amend("--text", self.new, key=key, refused="Pass --retire")  # not what the second option offers
        self.amend("--retire", key=key)
        self.assertEqual(self.requirements(), {})


class ThreeExactOptionsByRecord(ThreeExactOptions):
    """The same on a version 8 ledger, where each decision is its own file."""
    version = 8


class AmpAuthority(CardFixture):
    def deliveries(self, words):
        yield self.owner(words, meta={"fromUserID": "owner"})
        for client in ({}, {"fromDeviceID": "d"}, {"fromWebOrApp": True}):
            meta = {"fromUserID": "owner", "sentAt": 123, **client}
            yield self.owner(words, meta=meta)
            yield self.answer(words, meta=meta)
            yield self.owner(words, protocolMessageVersion=1, meta={**meta, "quickReply": "I'll record that next.",
                             "steer": True, "quickReplyPending": True, "quickReplyAfterDelivery": True})

    def test_owner_controls_bind_to_the_same_scope_across_deliveries(self):
        for i, message in enumerate(self.deliveries("")):
            with self.subTest(delivery=i):
                slug = f"run{i}"
                goal = self.begin(slug)["goal"]
                messages = []

                def send(ref, words):
                    item = deepcopy(message)
                    item.update(protocolMessageID=ref, createdAt=ago(0))
                    item["content"][0]["text"] = words
                    messages.append(item)
                    self.publish(*messages)

                scope = f"for goal {goal} run {slug}"
                grant = ("grant", "--principal", "owner", *self.direct)
                publish = ("--action", "publish", "--target", "release")
                send(f"other-{i}", f"Allow publish on release for goal {self.goal} run {slug}")
                self.refused(*grant, *publish, "--source-ref", f"other-{i}", *self.writer())
                send(f"allow-{i}", f"Allow publish on release {scope}")
                self.enter()
                self.observe()
                allowed = self.ok(*grant, *publish, "--source-ref", f"allow-{i}", *self.writer())["grant"]
                proof = allowed["source"]["observation"]["permission"]
                self.assertEqual((proof["goal"], proof["scope"]), (goal, slug))
                self.refused("effect", "--intend", "push", "--target", "release", *self.writer())
                self.refused("effect", "--intend", "publish", "--target", "other", *self.writer())
                op = self.ok("effect", "--intend", "publish", "--target", "release", *self.writer())["operation"]["id"]
                self.assertTrue(self.ok("effect", "--check", op, *self.writer())["authorized"])
                send(f"deny-{i}", f"Deny publish on release {scope}")
                key = self.ok(*grant, *publish, "--source-ref", f"deny-{i}", "--deny", *self.writer())["grant"]["id"]
                self.refused("effect", "--check", op, *self.writer())
                send(f"revoke-{i}", f"Revoke {key} {scope}")
                self.ok(*grant, "--source-ref", f"revoke-{i}", "--revoke", key, *self.writer())
                self.assertTrue(self.ok("effect", "--check", op, *self.writer())["authorized"])
                send(f"cancel-{i}", f"Cancel goal {goal}")
                result = self.ok("record", "--kind", "cancel", "--principal", "owner", "--source-ref", f"cancel-{i}",
                                 "--text", f"Cancel goal {goal}", *self.writer())
                self.assertEqual(result["status"], "cancelled")

    def test_every_control_delivery_rejects_non_original_or_obscured_messages(self):
        origins = ("fromExecutorThreadID", "threadSend", "fromToolUseID", "fromSubagentToolUseID", "fromAutomation",
                   "automationType", "scheduleID", "fromScheduleID", "fromPlugin", "watchdog", "relay",
                   "fromPersonalAccessToken", "fromPersonalAccessTokenID", "fromExternalPlatform")
        flags = [(k, True) for k in ("hidden", "collapsed", "edited", "isEdited", "quoted", "deleted", "truncated")]
        flags.extend([("visible", False), ("editedAt", ago(0)), ("deletedAt", ago(0))])
        flags.extend(("stopReason", reason) for reason in ("cancelled", "truncated", "length", "max_tokens"))
        messages, expected = [], []
        for i, message in enumerate(self.deliveries(self.message["content"][0]["text"])):
            expected.append(f"valid-{i}")
            messages.append({**message, "protocolMessageID": expected[-1]})
            for level in ("message", "meta", "state", "block"):
                cases = list(flags)
                if level in ("message", "meta"):
                    cases.extend((k, True) for k in origins)
                    cases.extend(("fromWebOrApp", value) for value in (False, None, 1, "true"))
                if level == "meta":
                    cases.extend([("fromUserID", "other"), ("fromUserID", None)])
                if level == "state":
                    cases.append(("type", "pending"))
                for marker, value in cases:
                    item = deepcopy(message)
                    item["protocolMessageID"] = f"{i}-{level}-{marker}-{len(messages)}"
                    if level == "message":
                        if marker in ("truncated", "deleted"):
                            continue  # These invalidate the entire export, as does an all-hidden prompt.
                        item[marker] = value
                    elif level == "block":
                        if marker == "hidden":
                            continue
                        item["content"][0][marker] = value
                    else:
                        item.setdefault(level, {})[marker] = value
                    messages.append(item)
        self.publish(*messages)
        result = self.lookup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertCountEqual([m["id"] for m in json.loads(result.stdout) if m["kind"] != "request"], expected)

    def test_control_refusals_tell_the_lead_how_to_retry(self):
        words = self.message["content"][0]["text"]
        answer = self.answer(words)
        block, pointer = answer["content"]
        cases = [self.owner(words, meta={"sentAt": 123}), self.owner(words, meta={"fromUserID": "other", "sentAt": 123}),
                 {**answer, "content": [block]}, {**answer, "protocolMessageVersion": 2},
                 {**answer, "content": [block, {**pointer, "text": "unrecognized"}]},
                 {**self.message, "content": [block, {"type": "text", "text": ""}]},
                 {**self.message, "content": [block, {"type": "text", "hidden": True, "text": "unknown"}]}]
        cases.extend(self.owner(words, meta={**answer["meta"], "fromWebOrApp": v}) for v in (False, None, 1, "true"))
        for message in self.deliveries(words):
            cases.extend([{**message, "deleted": True}, {**message, "truncated": True},
                          {**message, "content": [{**block, "hidden": True}, *message["content"][1:]]}])
        for message in cases:
            with self.subTest(message=message):
                self.publish(message)
                why = self.refused(*self.grant, *self.direct, *self.writer())
                self.assertRegex(why, "amp-sources|source lookup|inspect the non-text original|fresh direct")

    def test_only_fresh_scoped_originals_authorize_a_retry_and_effect(self):
        original = self.answer(self.message["content"][0]["text"])
        self.publish(original, {"role": "assistant", "content": [{"type": "text", "text": "private reply"}]})
        self.refused(*self.grant, *self.direct, "--recipient", "other", *self.writer())
        self.refused(*self.grant, *self.direct, "--target", "another", *self.writer())
        self.refused(*self.grant, *self.direct, "--conversation", "other", *self.writer())
        first = self.ok(*self.grant, *self.direct, *self.writer())["grant"]
        self.assertEqual(self.ok(*self.grant, *self.direct, *self.writer())["grant"], first)
        self.assertEqual(first["source"]["observation"]["permission"]["scope"], "one")
        sidecar = json.loads((self.workspace / "lifecycle.json").read_bytes())
        self.assertEqual(sidecar["grants"], [first])
        self.assertNotIn("private", self.last.stdout)
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(original["content"][1]["text"].encode(), path.read_bytes())
                self.assertNotIn(b"private reply", path.read_bytes())
        self.enter()
        self.observe()
        op = self.ok("effect", "--intend", "push", "--target", "feature", *self.writer())["operation"]["id"]
        self.publish({**original, "protocolMessageVersion": 2})
        self.refused("effect", "--check", op, *self.writer())
        self.publish({**original, "content": [{"type": "text", "text": f"Allow push on feature for goal {self.goal}"},
                                              original["content"][1]]})
        self.refused("effect", "--check", op, *self.writer())
        self.export.unlink()
        self.refused("effect", "--check", op, *self.writer())
        self.publish(original)
        self.assertTrue(self.ok("effect", "--check", op, *self.writer())["authorized"])

    @unittest.skipUnless(shutil.which("bun"), "bun is not installed to load the Amp plugin")
    def test_hook_only_points_the_lead_to_the_lookup_and_never_repeats_the_prompt(self):
        prompt = f"Cancel goal {self.goal}"
        self.assertEqual(test_run.Hooks.amp_event(self, "worker", "", prompt), {})
        result = test_run.Hooks.amp_event(self, "lead", "", prompt)["message"]
        self.assertFalse(result["display"])
        self.assertIn("intake.py amp-sources", result["content"])
        self.assertNotIn(prompt, result["content"])

    def test_deny_and_its_release_keep_the_owners_run_and_expiry(self):
        until = ago(-60)
        words = f"Deny launch on dates for goal {self.goal} run one until {until}"
        denial = {**self.message, "content": [{"type": "text", "text": words}]}
        self.publish(denial)
        command = ("grant", "--principal", "owner", "--source-ref", "M-original", "--action", "launch", "--target", "dates")
        self.refused(*command, *self.direct, "--deny", *self.writer())
        self.refused(*command, *self.direct, "--until", until, *self.writer())
        key = self.ok(*command, *self.direct, "--until", until, "--deny", *self.writer())["grant"]["id"]
        release = {**self.message, "protocolMessageID": "M-release", "createdAt": ago(0),
                   "content": [{"type": "text", "text": f"Revoke {key} for goal {self.goal} run one"}]}
        self.publish(denial, release)
        self.ok("grant", "--principal", "owner", "--source-ref", "M-release", "--revoke", key, *self.direct, *self.writer())
        self.enter()
        self.observe()
        self.assertIn("dates", self.ok("next")["launchable"])
        self.publish(denial)
        self.enter()
        self.assertNotIn("dates", self.ok("next")["launchable"])

    def test_no_relay_edit_ambiguous_identity_or_incomplete_export_can_grant(self):
        m = self.message
        before = (self.workspace / "lifecycle.json").read_bytes()
        for change in ({"role": "assistant"}, {"meta": {**m["meta"], "fromExecutorThreadID": "worker"}},
                       {"meta": {**m["meta"], "fromUserID": "other"}}, {"meta": {}},
                       self.answer(m["content"][0]["text"], meta={"fromUserID": "owner"}),
                       {"protocolMessageVersion": 1}, {"protocolMessageVersion": False}, {"protocolMessageVersion": None},
                       {"createdAt": None}, {"createdAt": ago(-5)}, {"content": m["content"] + [{"type": "image"}]},
                       {"content": [{"type": "text", "text": "Allow push on feature for goal other"}]},
                       {"content": [{"type": "text", "text": f"Allow push on feature for goal {self.goal} run two"}]},
                       {"content": [{"type": "text", "text": "Someone said: " + m["content"][0]["text"]}]}):
            with self.subTest(change=change):
                self.publish({**m, **change})
                self.refused(*self.grant, *self.direct, *self.writer())
        for change in ({"id": "worker"}, {"creatorUserID": "other"}, {"messages": [m, m]}, {"messages": None},
                       {"truncated": True}, {"complete": False}):
            self.publish(m, **change)
            self.refused(*self.grant, *self.direct, *self.writer())
        self.publish(m)
        self.env["AMP_CURRENT_THREAD_ID"] = "worker"
        self.refused(*self.grant, *self.direct, *self.writer())
        self.env["AMP_CURRENT_THREAD_ID"] = "lead"
        self.env["AMP_USER_ID"] = "other"
        self.refused(*self.grant, *self.direct, *self.writer())
        self.assertEqual((self.workspace / "lifecycle.json").read_bytes(), before)

    def test_saved_amp_observations_cannot_restore_a_missing_owner_control(self):
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
        host = self.original("M-original", "grant", self.message["content"][0]["text"], action="push",
                             target="feature", effect="allow", scope="one")
        self.host_file.write_text(json.dumps({**host, "host": "Amp"}))
        self.publish()
        self.refused(*self.grant, *self.direct, *self.writer())
        self.publish(self.message)
        self.ok(*self.grant, *self.direct, *self.writer())
        self.publish({**self.message, "protocolMessageVersion": 1})
        self.refused(*self.grant, *self.direct, *self.writer())

    def test_cancel_from_the_lead_export_needs_no_snapshot_or_private_message_dump(self):
        words = f"Cancel goal {self.goal}"
        original = self.answer(words)
        self.publish(original)
        sources = subprocess.check_output([sys.executable, "-B", SCRIPT.with_name("intake.py"), "amp-sources",
                                           self.workspace], env=self.env, text=True)
        self.assertIn("M-original", sources)
        self.assertNotIn(words, sources)
        self.assertNotIn(original["content"][1]["text"], sources)
        cancel = ("record", "--kind", "cancel", "--principal", "owner", "--source-ref", "M-original")
        self.refused(*cancel, "--text", "Cancel another goal", *self.writer())
        self.assertEqual(self.ok(*cancel, "--text", words, *self.writer())["status"], "cancelled")

    def test_a_pause_and_its_release_come_from_the_owners_exact_message(self):
        words, release = f"Pause goal {self.goal} until I approve the budget", f"Resume goal {self.goal}"
        pause = {**self.message, "content": [{"type": "text", "text": words}]}
        resume = {**self.message, "protocolMessageID": "M-resume", "content": [{"type": "text", "text": release}]}
        source = ("--principal", "owner", "--source-ref")
        self.publish(pause)
        self.ok("record", "--kind", "pause", *source, "M-original", "--text", words, *self.writer())
        self.publish(pause, resume)
        self.assertIn("I approve the budget", json.dumps(self.ok("next")))
        again = ("record", "--kind", "resume", "--pause-ref", "M-original", *source, "M-resume", "--text", release)
        self.publish(pause, {**resume, "meta": {**resume["meta"], "fromExecutorThreadID": "worker"}})
        self.refused(*again, *self.writer())
        self.publish(pause, resume)
        self.enter()
        self.ok(*again, *self.writer())
        self.assertNotIn("I approve the budget", json.dumps(self.ok("next")))

    def test_quoted_grant_records_nothing_before_a_verified_retry(self):
        self.publish(self.message)
        before = (self.workspace / "lifecycle.json").read_bytes()
        for channel, flags in (("conversation", ()), ("relay", ("--authenticated",)), ("owner-direct", ())):
            why = self.refused(*self.grant, "--source-channel", channel, *flags, *self.writer())
            self.assertIn("--source-ref", why)
            self.assertIn("--authenticated", why)
        self.assertEqual((self.workspace / "lifecycle.json").read_bytes(), before)
        self.ok(*self.grant, *self.direct, *self.writer())
        self.ok(*self.grant, *self.direct, *self.writer())
        self.assertEqual(len(json.loads((self.workspace / "lifecycle.json").read_bytes())["grants"]), 1)


class Intake(GoalRuns):
    planner = {"role": "planner", "scope": "date conventions", "seat": "judgment",
               "contribution": "research only", "discussion": "prepare calendar questions",
               "independence": "do not approve own work", "end": "calendar agreed"}

    def write(self, cmd, *args, reject=False):
        return (self.refused if reject else self.ok)(cmd, *args, *self.writer())

    def record(self, kind, source, words, *args, reject=False):
        return self.write("record", "--kind", kind, "--source-ref", source, "--principal", "owner",
                          "--authenticated", "--text", words, *args, reject=reject)

    def test_incomplete_lead_range_cannot_supply_an_original_or_grant(self):
        self.begin("one")
        self.permission("consent", "push", "feature")
        host = json.loads(self.host_file.read_bytes())
        host["ranges"] = [{"conversation": "lead", "after": None, "messages": ["consent"],
                           "through": "consent", "complete": False}]
        self.host_file.write_text(json.dumps(host))
        self.enter()
        self.assertEqual([i["id"] for i in self.ok("next")["intake"]], ["range:lead"])
        grant = ("grant", "--action", "push", "--target", "feature", "--principal", "owner",
                 "--source-channel", "owner-direct", "--authenticated", "--source-ref", "consent")
        self.write(*grant, reject=True)
        host["ranges"][0]["complete"] = True
        self.host_file.write_text(json.dumps(host))
        self.write("intake-sync", "--role", "lead")
        self.assertEqual([i["source"] for i in self.ok("next")["intake"]], ["consent"])
        self.write(*grant)

    def link_directive(self, words, purpose, scope, **fields):
        host = self.original("first", "directive", words, scope=scope, purpose=purpose, changed=False, **fields)
        key = self.record("directive", "first", words, "--scope", scope)["id"]
        test_run.keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger",
                        self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", "What is allowed?",
                        "--ruling", words, "--where", "first", "--at", host["messages"][-1]["at"]],
                       check=True, capture_output=True, env=self.env)
        self.write("link-ruling", "--source-ref", "first", "--principal", "owner", "--purpose", purpose, "--decision", "D1")
        return key

    def test_replacing_a_launch_directive_holds_the_old_budget_before_the_next_ruling(self):
        self.begin("one")
        self.enter()
        self.observe()
        key = self.link_directive("Allow one start", "budget", "goal", ceiling=1)
        self.write("budget", "--decision", "D1", "--ceiling", 1)
        self.assertIn("dates", self.ok("next")["launchable"])
        self.original("second", "directive", "No starts", purpose="budget", ceiling=0, supersedes=key, sourceRevision="v1")
        self.record("directive", "second", "No starts")
        self.assertNotIn("dates", self.ok("next")["launchable"])
        self.assertIn("D1", self.refused("reserve", "--task", "dates"))

    def test_replacing_a_limitation_directive_reopens_the_finding(self):
        self.begin("one")
        self.accept()
        path = self.root / "one-dates-handoff.md"
        self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "fail",
                     "--method", "compare", "--expected", "no date", "--observed", "uncertain date",
                     "--result-file", path).check_returncode()
        finding = "Q2:failure"
        key = self.link_directive("Allow uncertainty", "limitation", "one", finding=finding)
        limit = ("triage", "--finding", finding, "--disposition", "limitation", "--decision", "D1", "--basis", "unknown date")
        self.quality(*limit).check_returncode()
        self.assertEqual(self.ok("next")["quality"]["findings"][finding]["state"], "limitation")
        self.original("second", "directive", "Withdraw permission", scope="one", supersedes=key, sourceRevision="v1")
        self.record("directive", "second", "Withdraw permission", "--scope", "one")
        self.assertEqual(self.ok("next")["quality"]["findings"][finding]["state"], "reopened")
        self.assertNotEqual(self.quality(*limit).returncode, 0)

    def ack(self, route, presenter="lead"):
        host = json.loads(self.host_file.read_text())
        host.setdefault("deliveries", []).append({"id": "sent-" + route["id"], "route": route["id"], "to": route["to"],
                                                  "presenter": presenter, "state": "delivered"})
        self.host_file.write_text(json.dumps(host))
        self.write("acknowledge", "--request", route["request"], "--presenter", presenter)

    def forward(self, *, intent="implement", words="Check a third source", scope="goal"):
        return self.write("intake", "--host", "fixture", "--conversation", "old", "--source-ref", "m1",
                          "--scope", scope, "--revision", "v1", "--intent", intent, "--outcome", words)["receipt"]["id"]

    def disclose(self, key):
        reason = "The existing finding already reports the date as unknown"
        host = json.loads(self.host_file.read_text())
        receipt = "sent-" + key
        host.setdefault("deliveries", []).append({"id": receipt, "request": key, "to": "owner",
                                                  "state": "delivered", "text": reason})
        self.host_file.write_text(json.dumps(host))
        return ("resolve-directive", "--request", key, "--reason", reason, "--unaffected", "--disclosed", receipt)

    def test_direct_source_reopens_after_disclosure_and_needs_a_bound_replacement(self):
        self.begin("one")
        self.accept()
        self.close()
        words = "Do not invent a date"
        self.original("req", "directive", words, changed=False)
        key = self.record("directive", "req", words)["id"]
        resolve = self.disclose(key)
        self.write(*resolve)
        self.ok("report")
        self.assertEqual(self.verdict()["verdict"], "complete")
        host = json.loads(self.host_file.read_text())
        host["messages"] = [m for m in host["messages"] if m["id"] != "req"]
        self.host_file.write_text(json.dumps(host))
        self.deliver(self.refused)
        self.write(*resolve, reject=True)
        self.original("req", "directive", words, changed=False)
        self.assertTrue(self.wide()["accepted"])
        correction = "Compare a third source"
        self.original("req", "correction", correction, revision="v2")
        self.record("correction", "req", correction, reject=True)
        self.enter()
        self.observe()
        self.assertEqual(self.verdict()["verdict"], "continue")
        self.assertIn("supersedes", self.ok("next")["directiveGaps"][0]["step"])
        self.withdraw(self.refused)
        self.deliver(self.refused)
        self.begin("separate")
        self.enter()
        self.observe()
        self.assertFalse(self.ok("next")["directiveGaps"])
        self.ok("reserve", "--task", "dates")
        self.use("one")
        self.observe()
        fields = dict(changed=False, supersedes=key, sourceRevision="v2")
        for changes in ({"sourceRevision": "v1"}, {"author": "specialist"}, {"scope": "one"}, {"supersedes": "unknown"}):
            self.original("fresh", "directive", words, **{**fields, **changes})
            self.record("directive", "fresh", words, "--scope", changes.get("scope", "goal"), reject=True)
        self.original("fresh", "directive", words, **fields)
        fresh = self.record("directive", "fresh", words)["id"]
        self.assertTrue(self.record("directive", "fresh", words)["unchanged"])
        self.assertEqual([d["id"] for d in self.ok("next")["directiveGaps"]], [fresh])
        self.write(*self.disclose(fresh))
        self.assertTrue(self.wide()["accepted"])
        self.original("req", "correction", "Check four sources", revision="v3")
        self.deliver(self.refused)
        self.original("req", "correction", correction, revision="v2")
        self.deliver(self.ok)

    def test_replacement_keeps_incomplete_range_and_reconciles_the_old_handle(self):
        self.start(self.research, self.review, mandates=[self.planner], repoUrl=None, baseBranch=None)
        self.accept()
        assign = ("assign-role", "--role", "planner", "--next-action", "Check dates", "--handle-id")
        self.write(*assign, "old")
        words = "Choose a calendar"
        host = self.original("m1", "ruling", words, conversation="old", intent="design", outcome=words)
        page = dict(conversation="old", after=None, through="m1", messages=["m1"], complete=False)
        host["ranges"] = [page]
        self.host_file.write_text(json.dumps(host))
        self.withdraw(self.refused)
        self.assertEqual(self.write(*assign, "new")["receipt"]["pending"], ["range:planner:old"])
        host["ranges"] = []
        self.host_file.write_text(json.dumps(host))
        self.assertEqual(self.write(*assign, "another")["receipt"]["pending"], ["range:planner:old"])
        self.withdraw(self.refused)
        self.deliver(self.refused)
        host = json.loads(self.host_file.read_text())
        host["ranges"] = [{**page, "complete": True}]
        msg = next(m for m in host["messages"] if m["id"] == "m1")
        parts, msg["parts"] = msg["parts"], {}
        self.host_file.write_text(json.dumps(host))
        self.deliver(self.refused)
        msg["parts"] = parts
        self.host_file.write_text(json.dumps(host))
        self.enter()
        self.observe()
        self.assertFalse(self.wide()["accepted"])
        self.assertIn("--conversation old", self.ok("reconcile")["intake"][0]["do"])
        self.deliver(self.refused)
        sync = ("intake-sync", "--role", "planner", "--conversation")
        self.write(*sync, "unassigned", reject=True)
        synced = self.write(*sync, "old")["receipt"]
        self.assertEqual(synced["cursor"], "m1")
        key = self.forward(intent="design", words=words)
        self.assertEqual(synced["requests"], [key])
        self.withdraw(self.refused)
        route = self.write("route", "--request", key, "--role", "planner", "--disposition", "decline",
                           "--reason", "No dates need conversion")["receipt"]
        self.ack(route, "another")
        self.ok("review-decisions", "--impact", "The conversion does not apply")
        self.deliver(self.ok)

    def test_withdrawn_conversation_cannot_hide_conflicting_and_new_requests(self):
        goal = self.start(self.research, self.review, mandates=[self.planner], repoUrl=None, baseBranch=None,
                          acceptanceCriteria=["Do not invent a date"])["goal"]
        self.write("assign-role", "--role", "planner", "--next-action", "Check dates", "--handle-id", "old")
        words = "Choose a calendar"
        host = self.original("m1", "ruling", words, conversation="old", intent="design", outcome=words)
        host["ranges"] = [dict(conversation="old", after=None, through="m1", messages=["m1"], complete=False)]
        self.host_file.write_text(json.dumps(host))
        key = self.forward(intent="design", words=words)
        route = self.write("route", "--request", key, "--role", "lead", "--disposition", "decline",
                           "--reason", "No dates need conversion")["receipt"]
        self.ack(route)
        self.withdraw(self.ok)
        self.begin("two", goal)
        self.accept()
        self.original("m1", "correction", "Add C", conversation="old", revision="v2", intent="implement", outcome="Add C")
        host = self.original("m2", "ruling", "UTC", conversation="old", intent="design", outcome="UTC")
        host["ranges"][0].update(complete=True, through="m2", messages=["m1", "m2"])
        self.host_file.write_text(json.dumps(host))
        sync = ("intake-sync", "--role", "planner", "--conversation", "old")
        self.assertIn("conflicting", self.write(*sync, reject=True))
        self.assertEqual([r["id"] for r in self.ok("next")["intake"]], [key])
        self.assertIn("changed", self.deliver(self.refused))
        self.original("reply", "ruling", "Ignore C", resolves=key, route=route["id"], sourceRevision="v2", changed=False)
        resolved = self.write("route", "--request", key, "--role", "lead", "--disposition", "decline", "--principal", "owner",
                              "--answer-ref", "reply", "--reason", "Owner rescinded C")["receipt"]
        self.ack(resolved)
        self.assertIn("Unread messages", self.deliver(self.refused))
        page = self.write(*sync)["receipt"]
        self.assertEqual(page["cursor"], "m2")
        self.assertEqual(len(page["requests"]), 2)
        self.ack(self.write("route", "--request", page["requests"][1], "--role", "lead", "--disposition", "decline",
                            "--reason", "No date to convert")["receipt"])
        self.ok("review-decisions", "--impact", "No conversion needed")
        self.deliver(self.ok)

    def test_replacement_recovers_unread_correction_and_waits_for_an_actual_answer(self):
        self.start(self.research, self.review, mandates=[self.planner], repoUrl=None, baseBranch=None)
        self.accept()
        self.close()
        assign = ("assign-role", "--role", "planner", "--next-action", "Check sources", "--handle-id")
        self.write(*assign, "old")
        words = "Check a third source"
        host = self.original("m1", "correction", words, conversation="old", intent="implement", outcome=words)
        host["ranges"] = [{"conversation": "old", "after": None, "messages": ["m1"], "through": "m1", "complete": True}]
        self.host_file.write_text(json.dumps(host))
        self.assertIn("Unread messages", self.deliver(self.refused))
        replacement = self.write(*assign, "new")["receipt"]
        self.assertEqual(len(replacement["pending"]), 1)
        key = self.forward()
        self.assertEqual(replacement["pending"], [key])
        self.assertTrue(self.write(*assign, "new")["unchanged"])
        self.assertIn("Pending implement", self.deliver(self.refused))
        route = ("route", "--request", key, "--role", "planner", "--principal", "owner", "--disposition")
        self.write(*route, "decline", "--reason", "Ignore the correction", reject=True)
        question = self.write(*route, "clarify", "--reason", "Which source?")["receipt"]
        self.ack(question, "new")
        self.enter()
        self.observe()
        self.ok("review-decisions", "--impact", "Keep original evidence while the source is unclear")
        self.ok("report")
        verdict = self.verdict()
        self.assertEqual(verdict["verdict"], "blocked")
        self.assertIn("Which source?", verdict["blocked"]["condition"])
        self.assertIn("--answer-ref", verdict["blocked"]["recovery"])
        self.assertEqual(self.write(*assign, "replacement")["receipt"]["pending"], [key])
        self.deliver(self.refused)
        decline = (*route, "decline", "--reason", "Owner withdrew the request")
        self.write(*decline, reject=True)
        reply = dict(resolves=key, route=question["id"], sourceRevision="v1", changed=False)
        host = self.original("answer", "ruling", "No third source", conversation="replacement", **reply)
        host["ranges"].append({"conversation": "replacement", "after": None, "messages": ["answer"],
                               "through": "answer", "complete": True})
        self.host_file.write_text(json.dumps(host))
        sync = ("intake-sync", "--role", "planner")
        page = self.write(*sync)["receipt"]
        self.assertIsNone(page["cursor"])
        self.assertEqual(page["pendingAnswers"], [key])
        verdict = self.verdict()
        self.assertEqual(verdict["verdict"], "continue")
        self.assertIn("--answer-ref", verdict["next"]["do"])
        final = self.write(*decline, "--answer-ref", "answer", "--conversation", "replacement")["receipt"]
        self.assertEqual(self.write(*sync)["receipt"]["cursor"], "answer")
        self.write("acknowledge", "--request", key, "--presenter", "replacement", reject=True)
        self.ack(final, "replacement")
        self.ok("review-decisions", "--impact", "Owner withdrew the extra check")
        self.deliver(self.ok)

    def test_withdrawal_cannot_drop_an_unclassified_goal_request(self):
        goal = self.begin("one")["goal"]
        self.accept()
        self.begin("two", goal)
        self.accept()
        self.use("one")
        self.observe()
        key = self.forward()
        self.assertIn(key, self.withdraw(self.refused))
        route = ("route", "--request", key, "--role", "lead", "--disposition")
        question = self.write(*route, "clarify", "--reason", "Which source?")["receipt"]
        self.ack(question)
        self.assertIn(key, self.withdraw(self.refused))
        self.use("two")
        self.deliver(self.refused)
        self.use("one")
        answer = (*route, "decline", "--reason", "Owner confirms no change", "--answer-ref", "reply",
                  "--principal", "owner")
        reply = dict(resolves=key, route=question["id"], sourceRevision="v1", changed=False)
        self.original("reply", "ruling", "No change", author="specialist", **reply)
        self.write(*answer, reject=True)
        self.original("reply", "ruling", "No change", **{**reply, "route": "unrelated"})
        self.write(*answer, reject=True)
        self.original("reply", "ruling", "No change", **reply)
        result = self.write(*answer)["receipt"]
        self.assertIn(key, self.withdraw(self.refused))
        self.ack(result)
        self.withdraw(self.ok)
        self.write("intake", "--host", "fixture", "--conversation", "old", "--source-ref", "late",
                   "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", "More", reject=True)
        self.use("two")
        self.assertTrue(self.wide()["accepted"])
        self.original("reply", "ruling", "Actually, check the source", revision="v2", **reply)
        self.assertIn("changed", self.deliver(self.refused))
        self.original("confirm", "ruling", "Two sources suffice", **{**reply, "route": result["id"]})
        final = self.write(*route, "decline", "--reason", "Owner confirmed the scope", "--answer-ref", "confirm",
                           "--principal", "owner")["receipt"]
        self.ack(final)
        self.deliver(self.ok)

    def test_changed_original_reopens_without_a_range_and_requires_bound_owner_confirmation(self):
        self.begin("one")
        self.accept()
        words = "Choose a calendar"
        self.original("m1", "ruling", words, conversation="old", intent="design", outcome=words)
        key = self.forward(intent="design", words=words)
        route = ("route", "--request", key, "--role", "lead", "--principal", "owner", "--disposition")
        first = self.write(*route, "attach", "--link", "dates", "--reason", "Already covered")["receipt"]
        self.ack(first)
        self.ok("review-decisions", "--impact", "The calendar does not establish a date")
        self.assertTrue(self.wide()["accepted"])
        words = "Check a third source"
        self.original("m1", "correction", words, conversation="old", intent="implement", outcome=words, revision="v2")
        self.write("intake", "--host", "fixture", "--conversation", "old", "--source-ref", "m1", "--scope", "goal",
                   "--revision", "v2", "--intent", "implement", "--outcome", words, reject=True)
        self.enter()
        self.observe()
        out = self.ok("next")
        self.assertFalse(out["goalWide"]["accepted"])
        self.assertEqual([i["id"] for i in out["intake"]], [key])
        self.assertIn("changed", self.deliver(self.refused))
        decline = (*route, "decline", "--answer-ref", "answer", "--reason", "Owner rescinded the edit")
        reply = dict(resolves=key, route=first["id"], sourceRevision="v1", changed=False)
        self.original("answer", "ruling", "Keep two sources", **reply)
        self.write(*decline, reject=True)
        self.original("answer", "ruling", "Keep two sources", **{**reply, "sourceRevision": "v2"})
        final = self.write(*decline)["receipt"]
        self.assertTrue(self.write(*decline)["unchanged"])
        self.write(*decline, "--part", "unrelated", reject=True)
        self.write(*decline, "--conversation", "other", reject=True)
        self.ack(final)
        self.ok("review-decisions", "--impact", "The owner confirmed two sources")
        self.assertTrue(self.wide()["accepted"])
        self.original("m1", "correction", "Different words", conversation="old", intent="implement", outcome=words,
                      revision="v2")
        self.deliver(self.refused)
        self.original("m1", "correction", words, conversation="old", intent="implement", outcome=words, revision="v2")
        self.deliver(self.ok)

    def test_delivery_waits_for_a_disposition_and_confirmed_ack_without_rechecking(self):
        self.begin("one")
        accepted = self.accept()
        self.assertTrue(accepted["goalWide"]["accepted"])
        words = "Choose a calendar"
        key = self.write("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m17",
                         "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", words)["receipt"]["id"]
        route = ("route", "--request", key, "--role", "lead", "--disposition", "attach", "--link", "dates",
                 "--principal", "owner", "--reason", "Covered by dates")
        self.assertIn("observation", self.write(*route, reject=True))
        self.assertIn("Pending design request", self.deliver(self.refused))
        self.original("m17", "ruling", words, conversation="planner", intent="design", outcome=words, revision="v2")
        self.assertIn("revision", self.write(*route, reject=True))
        self.assertFalse(self.ok("next")["goalAccepted"])
        host = self.original("m17", "ruling", words, conversation="planner", intent="design", outcome=words)
        receipt = self.write(*route)["receipt"]
        changes = self.ok("next")["decisionQueue"]["changes"]
        self.assertIn("request:" + key, [change["id"] for change in changes])
        self.ok("review-decisions", "--impact", "The calendar cannot establish a missing date",
                "--area", "R1", "settled", "The source dates remain unknown")
        ack = ("acknowledge", "--request", key, "--presenter", "lead")
        self.assertIn("unconfirmed", self.write(*ack, reject=True))
        self.enter()
        self.observe()
        out = self.ok("next")
        self.assertEqual([r["id"] for r in out["intake"]], [key])
        self.assertTrue(out["quality"]["allCovered"])
        self.assertFalse(out["goalAccepted"])
        self.assertFalse(out["goalWide"]["accepted"])
        self.assertEqual(self.verdict()["verdict"], "continue")
        self.assertIn("Pending design request", self.deliver(self.refused))
        host["deliveries"] = [{"id": "ack", "route": receipt["id"], "to": "planner", "presenter": "lead",
                               "state": "delivered"}]
        self.host_file.write_text(json.dumps(host))
        self.write(*ack)
        out = self.ok("next")
        self.assertEqual(out["intake"], [])
        self.assertEqual(out["quality"], accepted["quality"])
        self.assertTrue(out["goalAccepted"])
        self.assertTrue(out["goalWide"]["accepted"])
        self.assertEqual(self.deliver(self.ok)["status"], "delivered")

    def test_a_siblings_pending_request_holds_only_its_goal(self):
        goal = self.begin("one")["goal"]
        self.accept()
        self.begin("two", goal)
        self.accept()
        self.use("one")
        self.observe()
        self.assertTrue(self.wide()["accepted"])
        self.write("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m17",
                   "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", "Choose a calendar")
        self.use("two")
        self.assertIn("one: Pending design request", self.deliver(self.refused))
        out = self.ok("next")
        self.assertTrue(out["goalAccepted"])
        self.assertFalse(out["goalWide"]["accepted"])
        self.begin("unrelated")
        self.enter()
        self.observe()
        self.assertFalse(self.ok("next")["intake"])
        self.ok("reserve", "--task", "dates")

    def test_only_missed_requests_for_this_goal_hold_delivery_before_intake_sync(self):
        self.begin("other")
        words = "Choose a calendar"
        self.original("m1", "ruling", words, conversation="planner", intent="design", outcome=words)
        self.use("demo")
        self.start(self.research, self.review, mandates=[self.planner], repoUrl=None, baseBranch=None)
        self.accept()
        self.write("assign-role", "--role", "planner", "--handle-id", "planner", "--next-action", "Check calendar")
        host = self.original("m2", "ruling", "Thanks", conversation="planner")
        host["messages"][-1]["parts"] = {}
        host["ranges"] = [{"conversation": "planner", "after": None, "messages": ["m1", "m2"],
                           "through": "m2", "complete": True}]
        self.host_file.write_text(json.dumps(host))
        self.assertTrue(self.wide()["accepted"])
        host = self.original("m3", "ruling", words, conversation="planner", intent="design", outcome=words)
        host["ranges"][0].update(messages=["m1", "m2", "m3"], through="m3")
        self.host_file.write_text(json.dumps(host))
        self.assertIn("Unread messages for planner", self.deliver(self.refused))
        key = self.write("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m3",
                         "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome", words)["receipt"]["id"]
        self.assertEqual([r["id"] for r in self.ok("next")["intake"]], [key])
        self.assertIn("Pending design request", self.deliver(self.refused))
        route = self.write("route", "--request", key, "--role", "lead", "--disposition", "decline",
                           "--reason", "No date to convert")["receipt"]
        self.ok("review-decisions", "--impact", "No conversion is needed for an unknown date")
        host["deliveries"] = [{"id": "sent", "route": route["id"], "to": "planner", "presenter": "lead",
                               "state": "delivered"}]
        self.host_file.write_text(json.dumps(host))
        self.write("acknowledge", "--request", key, "--presenter", "lead")
        self.assertTrue(self.wide()["accepted"])
        self.original("m3", "ruling", words, conversation="planner", intent="design", outcome=words, revision="v2")
        self.assertIn("conflicting", self.write("intake-sync", "--role", "planner", reject=True))
        self.assertIn("changed", self.deliver(self.refused))
        self.assertEqual([r["id"] for r in self.ok("next")["intake"]], [key])
        host = self.original("m4", "ruling", "No conversion", conversation="planner", resolves=key, route=route["id"],
                             sourceRevision="v2", changed=False)
        host["ranges"][0].update(messages=["m1", "m2", "m3", "m4"], through="m4")
        self.host_file.write_text(json.dumps(host))
        self.assertEqual([r["id"] for r in self.ok("next")["intake"]], [key])
        confirmed = self.write("route", "--request", key, "--role", "lead", "--disposition", "decline",
                               "--reason", "Owner confirmed no conversion", "--answer-ref", "m4",
                               "--conversation", "planner", "--principal", "owner")["receipt"]
        self.ack(confirmed)
        synced = self.write("intake-sync", "--role", "planner")["receipt"]
        self.assertEqual(synced["cursor"], "m4")
        self.assertEqual(synced["requests"], [key])
        self.ok("review-decisions", "--impact", "Owner confirmed the existing result")
        self.deliver(self.ok)

    def test_restored_receipts_preserve_the_request_obligation_and_active_pause(self):
        self.begin("one")
        words = "Check the third source"
        self.original("m", "correction", words, conversation="planner", intent="implement", outcome=words)
        forward = ("intake", "--host", "fixture", "--conversation", "planner", "--source-ref", "m",
                   "--scope", "goal", "--revision", "v1", "--intent", "implement", "--outcome", words)
        receipt = self.write(*forward)["receipt"]
        event = ("correction", "m", words, "--conversation", "planner")
        self.record(*event)
        self.original("p", "pause", "Hold", release="Owner confirmation")
        self.record("pause", "p", "Hold")
        self.assertTrue(self.ok("next")["storage"]["current"])
        shutil.rmtree(self.workspace.parent)
        subprocess.run([sys.executable, "-B", SCRIPT, "restore", "--handle", "lead"], env=self.env,
                       check=True, capture_output=True)
        self.assertEqual(self.write(*forward)["receipt"], receipt)
        self.assertTrue(self.record(*event)["unchanged"])
        out = self.ok("next")
        self.assertEqual(out["pause"]["source"], "p")
        self.assertEqual([d["id"] for d in out["directiveGaps"]], [receipt["id"]])
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))

    def test_flag_quotations_authorship_scope_revision_and_replay(self):
        self.begin("one")
        source = ("correction", "original", "Use the third source")
        self.assertIn("observation", self.record(*source, reject=True))
        self.original("different", "correction", source[2])
        self.record(*source, reject=True)
        self.original("original", "correction", source[2], author="specialist")
        self.record(*source, reject=True)
        self.original("original", "correction", source[2], scope="two")
        self.record(*source, reject=True)
        host = self.original("original", "correction", source[2])
        host["ownershipRevision"] += 1
        self.host_file.write_text(json.dumps(host))
        self.record(*source, reject=True)
        host["ownershipRevision"] -= 1
        self.host_file.write_text(json.dumps(host))
        self.record(*source[:2], "Use the first source", reject=True)
        first = self.record(*source)
        replay = self.record(*source)
        self.assertTrue(replay["unchanged"])
        self.assertEqual(first["id"], replay["id"])
        self.original("original", "correction", source[2], revision="v2")
        self.assertIn("conflicting", self.record(*source, reject=True))
        self.assertEqual(len(self.ok("next")["directiveGaps"]), 1)

    def test_attaching_work_requires_a_recorded_instruction_and_current_original(self):
        self.begin("one")
        self.enter()
        self.observe()
        words = "Compare dates"
        host = self.original("build", "directive", words, conversation="other", intent="implement", outcome=words,
                             changed=False)
        request = self.write("intake", "--host", "fixture", "--conversation", "other", "--source-ref", "build",
                             "--scope", "goal", "--revision", "v1", "--intent", "implement", "--outcome", words)["receipt"]
        route = ("route", "--request", request["id"], "--role", "lead", "--reason", "One producer",
                 "--disposition", "attach", "--principal", "owner", "--link", "dates")
        self.assertIn("record", self.write(*route, reject=True))
        event = self.record("directive", "build", words, "--conversation", "other")
        self.assertEqual(event["id"], request["id"])
        self.write(*route)
        self.plan({**self.research, "request": request["id"]}, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        host["messages"][0]["revision"] = "v2"
        self.host_file.write_text(json.dumps(host))
        self.assertIn("request changed", self.refused("reserve", "--task", "dates"))

    def test_withdrawal_reopens_the_attachment_and_holds_only_dependent_work(self):
        self.begin("one")
        self.enter()
        self.observe()
        words = "Check a third source"
        self.original("m1", "directive", words, conversation="old", intent="implement", outcome=words)
        key = self.forward()
        self.record("directive", "m1", words, "--conversation", "old")
        route = ("route", "--request", key, "--role", "lead", "--principal", "owner", "--disposition")
        attach = (*route, "attach", "--link", "dates", "--reason", "One producer")
        first = self.write(*attach)["receipt"]
        self.ack(first)
        calendar = {**self.research, "name": "calendar", "seatReason": "Resolve conflicting sources for calendar",
                    "acceptance": ["Name the calendar"]}
        self.plan({**self.research, "request": key}, calendar, self.review,
                  rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        self.ok("reserve", "--task", "dates")
        self.permission("start", "launch", "dates")
        self.write("grant", "--action", "launch", "--target", "dates", "--principal", "owner", "--authenticated",
                   "--source-channel", "owner-direct", "--source-ref", "start")
        op = self.write("effect", "--intend", "launch", "--target", "dates")["operation"]["id"]
        self.original("stop", "directive", "Drop the third source", changed=False, supersedes=key, sourceRevision="v1",
                      resolves=key, route=first["id"])
        replacement = self.record("directive", "stop", "Drop the third source")["id"]
        self.assertIn("supersed", self.write("effect", "--check", op, reject=True))
        self.write("effect", "--settle", op, "--outcome", "absent", "--evidence", "host listing")
        self.enter()
        self.observe()
        self.assertIn("supersed", self.refused("dispatch", "--prepare", "--task", "dates", "--handle-id", "worker"))
        self.ok("release", "--task", "dates")
        out = self.ok("next")
        self.assertEqual(out["launchable"], ["calendar"])
        self.assertEqual([r["id"] for r in out["intake"]], [key])
        self.assertIn("supersed", self.refused("reserve", "--task", "dates"))
        self.write(*attach, reject=True)
        self.write(*route, "amend", "--link", key, "--reason", "Restore the old task", "--answer-ref", "stop", reject=True)
        updated = self.write(*route, "amend", "--link", replacement, "--reason", "Withdrawn", "--answer-ref", "stop")["receipt"]
        self.assertTrue(self.ok("next")["intake"])
        self.ack(updated)
        self.assertFalse(self.ok("next")["intake"])
        self.refused("reserve", "--task", "dates")
        self.ok("reserve", "--task", "calendar")

    def test_superseded_instruction_cannot_be_attached_but_its_replacement_can(self):
        self.begin("one")
        self.enter()
        self.observe()
        words = "Check a third source"
        self.original("m1", "directive", words, conversation="old", intent="implement", outcome=words)
        key = self.forward()
        self.record("directive", "m1", words, "--conversation", "old")
        revised = "Check a fourth source instead"
        self.original("m2", "correction", revised, conversation="old", intent="implement", outcome=revised,
                      supersedes=key, sourceRevision="v1")
        new = self.record("correction", "m2", revised, "--conversation", "old")["id"]
        self.write("intake", "--host", "fixture", "--conversation", "old", "--source-ref", "m2", "--revision", "v1",
                   "--scope", "goal", "--intent", "implement", "--outcome", revised)
        route = ("route", "--role", "lead", "--principal", "owner", "--reason", "One producer", "--request")
        self.write(*route, key, "--disposition", "attach", "--link", "dates", reject=True)
        self.write(*route, key, "--disposition", "amend", "--link", key, reject=True)
        self.ack(self.write(*route, key, "--disposition", "decline")["receipt"])
        self.ack(self.write(*route, new, "--disposition", "attach", "--link", "dates")["receipt"])
        self.assertFalse(self.ok("next")["intake"])
        self.plan({**self.research, "request": new}, self.review, rootSlug="one", repoUrl=None, baseBranch=None,
                  acceptanceCriteria=["Do not invent a date"])
        self.ok("sync", seen=False)
        self.ok("reserve", "--task", "dates")

    def test_transferred_work_cannot_disappear_when_a_member_withdraws(self):
        goal = self.begin("one")["goal"]
        self.begin("two", goal)
        self.original("more", "correction", "Check C too")
        key = self.record("correction", "more", "Check C too")["id"]
        resolve = ("resolve-directive", "--request", key, "--reason", "Reassign the source check")
        self.write(*resolve, "--transfer", "one")
        self.use("one")
        self.write(*resolve, "--transfer", "two", reject=True)
        self.use("two")
        self.withdraw(self.ok)
        self.write(*resolve, "--clarify", reject=True)
        self.use("one")
        self.assertIn("transfer", self.withdraw(self.refused, source="drop-one"))
        self.assertEqual([item["id"] for item in self.ok("next")["directiveGaps"]], [key])

    def test_rule_without_message_rechecks_revocation_and_cannot_replace_consent(self):
        self.start({**self.research, "launchRule": "rule"}, self.review)
        self.enter()
        self.observe()
        self.assertIn("kickoff rule", self.refused("reserve", "--task", "dates"))
        host = self.original("rule", "grant", "Allow internal worker launches", author="policy",
                             action="launch", effect="allow", target="dates")
        rule = host["messages"].pop()
        rule.pop("conversation")
        rule.update(active=True, requiresOwner=False, restrictions="Internal research only")
        host["rules"] = [rule]
        self.host_file.write_text(json.dumps(host))
        grant = ("grant", "--principal", "policy", "--source-channel", "host-rule", "--source-ref", "rule",
                 "--authenticated", "--target", "dates", "--action", "launch")
        self.write(*grant)
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        op = self.write("effect", "--intend", "launch", "--target", "dates")["operation"]["id"]
        self.assertTrue(self.write("effect", "--check", op)["authorized"])
        rule["active"] = False
        self.host_file.write_text(json.dumps(host))
        self.write("effect", "--check", op, reject=True)
        absent = ("effect", "--settle", op, "--outcome", "absent", "--evidence", "host listing")
        self.write(*absent, reject=True)
        self.observe()
        self.write(*absent)
        self.ok("release", "--task", "dates")
        self.assertIn("kickoff rule", self.refused("reserve", "--task", "dates"))
        self.write(*grant, reject=True)
        rule.update(active=True, requiresOwner=True)
        self.host_file.write_text(json.dumps(host))
        self.write(*grant, reject=True)

    def test_late_pause_and_stale_releases_cannot_displace_the_latest_owner_hold(self):
        self.begin("one")
        self.enter()
        self.observe()
        for source, at in (("newer", "2026-01-02T00:00:00Z"), ("older", "2026-01-02T00:45:00+01:00")):
            self.original(source, "pause", "Hold", at=at, release=f"Release {source}")
            self.record("pause", source, "Hold")
        self.enter()
        self.observe()
        self.assertEqual(self.ok("next")["pause"]["source"], "newer")
        for ref in ("older", "newer"):
            self.original(f"stale-{ref}", "resume", "Go", pauseRef=ref, at="2026-01-01T23:55:00Z")
            self.record("resume", f"stale-{ref}", "Go", "--pause-ref", ref, reject=True)
        held = self.ok("next")
        self.assertIn("Release newer", held["pause"]["condition"])
        self.assertEqual(held["launchable"], [])
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))
        self.original("go", "resume", "Go", pauseRef="newer", at="2026-01-02T00:01:00Z")
        self.record("resume", "go", "Go", "--pause-ref", "newer")
        self.original("late", "pause", "Hold", at="2026-01-01T23:50:00Z", release="Release late")
        self.record("pause", "late", "Hold")
        self.enter()
        self.observe()
        self.assertEqual(self.ok("next")["launchable"], ["dates"])

    def test_member_pause_keeps_sibling_live_and_survives_an_unrelated_release(self):
        goal = self.begin("one")["goal"]
        self.begin("two", goal)
        self.enter()
        self.observe()
        self.use("one")
        self.observe()
        self.original("hold", "pause", "Hold one", scope="one", release="Owner confirms sources")
        self.record("pause", "hold", "Hold one", "--scope", "one")
        self.assertFalse(self.ok("next")["launchable"])
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))
        self.use("two")
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        self.original("release", "resume", "Release", pauseRef="hold")
        self.record("resume", "release", "Release", "--pause-ref", "hold", reject=True)
        self.use("one")
        self.assertIn("confirms sources", self.ok("next")["pause"]["condition"])
        self.original("go", "resume", "Go", scope="one", pauseRef="hold")
        self.record("resume", "go", "Go", "--scope", "one", "--pause-ref", "hold")
        self.assertEqual(self.ok("next")["launchable"], ["dates"])

    def test_disputed_release_reinstates_only_its_pause_until_a_fresh_release(self):
        goal = self.begin("one")["goal"]
        self.begin("two", goal)
        self.enter()
        self.observe()
        self.use("one")
        self.observe()
        self.original("hold", "pause", "Hold one", scope="one", release="Owner confirms sources")
        self.record("pause", "hold", "Hold one", "--scope", "one")
        release = ("--scope", "one", "--pause-ref", "hold")
        self.original("go", "resume", "Go", scope="one", pauseRef="hold")
        self.record("resume", "go", "Go", *release)
        token = self.ok("next")["token"]
        self.original("go", "resume", "Keep waiting", scope="one", pauseRef="hold")
        self.assertIn("pause", self.refused("reserve", "--task", "dates", seen=token))
        self.enter()
        self.observe()
        held = self.ok("next")
        self.assertEqual(held["pause"]["source"], "hold")
        self.assertIn("go", held["pause"]["recovery"])
        self.assertFalse(held["launchable"])
        self.use("two")
        self.observe()
        self.ok("reserve", "--task", "dates")
        self.use("one")
        self.record("resume", "go", "Keep waiting", *release, reject=True)
        self.original("confirm", "resume", "Sources confirmed", scope="one", pauseRef="hold")
        self.record("resume", "confirm", "Sources confirmed", *release)
        self.enter()
        self.observe()
        self.assertEqual(self.ok("next")["launchable"], ["dates"])
        original = self.host_file.read_bytes()
        self.host_file.unlink()
        self.assertIn("pause", self.refused("reserve", "--task", "dates"))
        self.host_file.write_bytes(original)
        self.ok("reserve", "--task", "dates")

    def test_delivery_rechecks_a_siblings_release_and_accepts_the_restored_original(self):
        goal = self.begin("one")["goal"]
        self.accept()
        self.close()
        self.original("hold", "pause", "Hold one", scope="one", release="Owner confirms sources")
        self.record("pause", "hold", "Hold one", "--scope", "one")
        self.original("go", "resume", "Go", scope="one", pauseRef="hold")
        self.record("resume", "go", "Go", "--scope", "one", "--pause-ref", "hold")
        self.begin("two", goal)
        self.accept()
        host = json.loads(self.host_file.read_text())
        host["messages"] = [m for m in host["messages"] if m["id"] != "go"]
        self.host_file.write_text(json.dumps(host))
        self.enter()
        self.use("one")
        self.observe()
        self.use("two")
        self.observe()
        self.assertTrue(self.wide()["accepted"])
        self.assertIn("pause", self.deliver(self.refused))
        self.original("go", "resume", "Go", scope="one", pauseRef="hold", revision="v2")
        self.assertIn("pause", self.deliver(self.refused))
        self.original("go", "resume", "Go", scope="one", pauseRef="hold")
        self.deliver(self.ok)

    def amend_date(self, number, words, *, directive=True):
        source, decision = f"date-{number}", f"D{number}"
        kind = "directive" if directive is True else directive or "ruling"
        host = self.original(source, kind, words, scope="one", purpose="amend", criterion="R1")
        key = self.record(kind, source, words, "--scope", "one")["id"] if directive else None
        test_run.keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
        subprocess.run([sys.executable, "-B", test_run.DECISIONS, "import", "--ledger",
                        self.root / ".nthplusio-skills/decisions.json", "--kind", "ask", "--question", "Which dates?",
                        "--ruling", words, "--where", source, "--at", host["messages"][-1]["at"]],
                       check=True, capture_output=True, env=self.env)
        self.write("link-ruling", "--source-ref", source, "--principal", "owner", "--purpose", "amend", "--decision", decision)
        amended = self.quality("amend", "--criterion", "R1", "--decision", decision, "--text", words)
        self.assertEqual(amended.returncode, 0, amended.stderr)
        return key, json.loads(amended.stdout)["amendment"]

    def resolve_date(self, key, amendment, *, reject=False):
        return self.write("resolve-directive", "--request", key, "--reason", "Check date sources",
                          "--amendment", amendment, reject=reject)

    def test_appended_directives_share_the_current_check(self):
        self.begin("one")
        self.enter()
        self.observe()
        self.quality("freeze").check_returncode()
        text = "Do not invent a date"
        links = []
        for n, extra in enumerate((" before 1900", "; compare sources.", "\nList conflicts.", " Explain gaps."), 1):
            text += extra
            links.append(self.amend_date(n, text))
            if n == 1:
                self.resolve_date(*links[0])
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=[text])
        self.ok("sync", seen=False)
        self.assertIn(links[0][0], self.ok("next")["decisionQueue"]["unresolvedDirectives"])
        for index in (2, 0, 3, 1):
            self.resolve_date(*links[index])
        self.ok("review-decisions", "--impact", "Verify all four requirements", "--area", "R1", "research", "dates")
        result = self.attempt("dates")
        self.attempt("review")
        self.check("--result-file", result, *(arg for key, _ in links for arg in ("--directive", key)))
        self.assertFalse(self.ok("next")["directiveGaps"])

    def test_a_rewrite_breaks_the_link_even_if_the_original_words_return(self):
        self.begin("one")
        self.enter()
        self.quality("freeze").check_returncode()
        text = "Do not invent a date before 1900"
        link = self.amend_date(1, text)
        longer = self.amend_date(2, text + ". List conflicts.")
        inserted = self.amend_date(3, text + ". List all conflicts.")
        self.resolve_date(*longer, reject=True)
        restored = self.amend_date(4, text)
        self.resolve_date(*inserted, reject=True)
        self.resolve_date(*link)
        self.amend_date(5, text + "0")
        self.resolve_date(*restored, reject=True)
        self.amend_date(6, text)
        self.resolve_date(*link, reject=True)

    def test_restoring_words_cannot_restore_saved_directive_links(self):
        self.begin("one")
        self.enter()
        self.observe()
        self.quality("freeze").check_returncode()
        text = "Use only June dates; include offsets"
        links = [self.amend_date(1, "Use only June dates"), self.amend_date(2, text)]
        for link in links:
            self.resolve_date(*link)
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=[text])
        self.ok("sync", seen=False)
        self.ok("review-decisions", "--impact", "Use June dates", "--area", "R1", "research", "dates")
        result = self.attempt("dates")
        self.attempt("review")
        flags = [arg for key, _ in links for arg in ("--directive", key)]
        self.check("--result-file", result, *flags)
        self.ok("review-decisions", "--impact", "June checked", "--area", "R1", "settled", "Verified dates and offsets")
        self.assertTrue(self.ok("next")["goalAccepted"])

        self.amend_date(3, text.replace("June", "July"), directive=False)
        self.resolve_date(*links[0], reject=True)
        self.amend_date(4, text, directive=False)
        self.ok("sync")
        for link in links:
            self.resolve_date(*link, reject=True)
        view = self.ok("next")
        keys = [key for key, _ in links]
        self.assertCountEqual(view["decisionQueue"]["unresolvedDirectives"], keys)
        self.assertCountEqual([d["id"] for d in view["directiveGaps"] if "resolve-directive" in d["step"]], keys)
        self.assertFalse(view["goalAccepted"])
        self.assertIn("resolve-directive", self.refused("review-decisions", "--impact", "Dates restored"))
        for task in ("dates", "review"):
            self.assertIn("resolve-directive", self.quality("brief", "--task", task).stderr)
        # A failing check needs no fresh verifier, so it reaches the directive gate even with a stale brief.
        for outcome in ("pass", "fail"):
            check = self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", outcome,
                                 "--method", "compare dates", "--expected", "June", "--observed", "June",
                                 "--result-file", result, *flags)
            self.assertEqual(check.returncode, 1, check.stderr)
            if outcome == "fail":
                self.assertIn(keys[0], check.stderr)

    def test_relink_during_a_suffix_rewrite_cannot_restore_the_rewritten_link(self):
        self.begin("one")
        self.enter()
        self.quality("freeze").check_returncode()
        text = "Use only June dates; include offsets"
        first = self.amend_date(1, "Use only June dates")
        second = self.amend_date(2, text)
        self.resolve_date(*first)
        self.resolve_date(*second)
        self.amend_date(3, text.replace("offsets", "sources"), directive=False)
        self.resolve_date(*first)
        self.resolve_date(*second, reject=True)
        self.amend_date(4, text, directive=False)
        self.assertCountEqual(self.ok("next")["decisionQueue"]["unresolvedDirectives"], [first[0], second[0]])
        self.resolve_date(*first)
        self.resolve_date(*second, reject=True)
        self.assertEqual(self.ok("next")["decisionQueue"]["unresolvedDirectives"], [second[0]])

    def test_a_correction_stays_open_until_a_task_owns_the_check_that_catches_it(self):
        self.begin("one")
        self.enter()
        self.observe()
        self.quality("freeze").check_returncode()
        words = "Do not invent a date; never use the upload date."
        key, amendment = self.amend_date(1, words, directive="correction")
        guard = {**self.research, "name": "guard", "scopedGoal": "Add the upload date check", "seatReason": "The rule has exceptions",
                 "acceptance": ["A test fails when the upload date is used"]}
        self.plan(self.research, guard, self.review, rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=[words])
        self.ok("sync", seen=False)
        self.quality("freeze").check_returncode()
        resolve = ("resolve-directive", "--request", key, "--reason", "The upload date was wrong", "--amendment", amendment)
        for flags in ((), ("--guard", "R1"), ("--guard", "guard.2")):
            self.write(*resolve, *flags, reject=True)
            self.assertEqual(self.ok("next")["decisionQueue"]["unresolvedDirectives"], [key])
        self.write(*resolve, "--guard", "guard.1")
        self.assertEqual(self.ok("next")["decisionQueue"]["unresolvedDirectives"], [])
        # Without the criterion nothing catches the mistake any more, so the correction is open again.
        path = self.workspace / "quality.json"
        record = json.loads(path.read_text())
        next(c for c in record["criteria"] if c["id"] == "guard.1")["status"] = "retired"
        path.write_text(json.dumps(record))
        self.assertEqual(self.ok("next")["decisionQueue"]["unresolvedDirectives"], [key])

    def test_changed_result_needs_a_linked_amendment_check_and_each_members_disposition(self):
        goal = self.begin("one")["goal"]
        self.accept()
        self.begin("other", goal)
        self.accept()
        self.use("one")
        self.observe()
        words = "Compare three sources before accepting a date"
        self.original("m1", "correction", "Check a third source", scope="one", conversation="old",
                      intent="implement", outcome="Check a third source")
        request = self.forward(scope="one")
        self.record("correction", "m1", "Check a third source", "--conversation", "old", "--scope", "one")
        route = ("route", "--request", request, "--role", "lead", "--principal", "owner", "--disposition")
        question = self.write(*route, "clarify", "--reason", "Which sources count?")["receipt"]
        self.ack(question)
        self.original("m1", "correction", words, scope="one", conversation="old", revision="v2", intent="implement", outcome=words)
        host = self.original("third", "correction", words, scope="one", purpose="amend", criterion="R1",
                             resolves=request, route=question["id"], sourceRevision="v2", supersedes=request)
        answer = ("--reason", "Owner wants three sources", "--answer-ref", "third")
        self.write(*route, "decline", *answer, reject=True)
        self.write(*route, "amend", *answer, "--link", request, reject=True)
        key = self.record("correction", "third", words, "--scope", "one")["id"]
        self.ack(self.write(*route, "amend", *answer, "--link", key)["receipt"])
        self.assertFalse(self.ok("next")["intake"])
        self.assertIn("resolve-directive", self.refused("review-decisions", "--impact", "No impact on the result"))
        resolve = ("resolve-directive", "--request", key, "--reason", "The date must now have three sources")
        self.write(*resolve, "--criterion", "R1", reject=True)
        self.write(*resolve, "--unaffected", "--disclosed", "fiction", reject=True)
        self.withdraw(self.refused)
        ledger = self.root / ".nthplusio-skills/decisions.json"
        test_run.keep_version_7(("import",), self.root / ".nthplusio-skills/decisions.json")
        subprocess.run([sys.executable, "-B", SCRIPT.with_name("decisions.py"), "import", "--ledger", ledger,
                        "--kind", "ask", "--question", "How many sources?", "--ruling", words,
                        "--where", "third", "--at", host["messages"][-1]["at"]], check=True, capture_output=True, env=self.env)
        amend = ("amend", "--criterion", "R1", "--decision", "D1", "--text", words)
        self.assertIn("link-ruling", self.quality(*amend).stderr)
        self.write("link-ruling", "--source-ref", "third", "--principal", "owner", "--purpose", "amend", "--decision", "D1")
        updated = self.quality(*amend)
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.plan(self.research, self.review, rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=[words])
        self.ok("sync", seen=False)
        self.assertIn("a correction needs a check", self.write(*resolve, "--amendment", "A1", reject=True))
        self.write(*resolve, "--amendment", "A1", "--no-guard", " ", reject=True)
        self.write(*resolve, "--amendment", "A1", "--no-guard", "The owner raised the bar; nobody made a mistake")
        self.attempt("review")
        queue = self.ok("next")["decisionQueue"]
        change = next(c for c in queue["changes"] if c["id"] == "directive:" + key)
        self.assertEqual(change["areas"], ["R1"])
        self.assertIn("Q1", change["finished"])
        self.assertIn("--change", self.refused("review-decisions", "--impact", "No impact on the result",
                                               "--area", "R1", "settled", "The owner already decided"))
        self.ok("review-decisions", "--impact", "Check the new source", "--area", "R1", "settled",
                "The owner required three sources in D1")
        self.assertEqual(self.state()["run"]["decisionReview"]["links"][key]["amendment"], "A1")
        proof = self.root / "three.md"
        proof.write_text("A: April 1, B: April 2, C: April 2. No verified date.")
        self.check("--result-file", proof)
        self.assertFalse(self.ok("next")["goalAccepted"])
        check = self.quality("check", "--criterion", "R1", "--reviewer", self.handles()[-1], "--outcome", "pass",
                             "--method", "read A, B and C", "--expected", "no date", "--observed", "C agrees only with B",
                             "--result-file", proof, "--directive", key)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertTrue(self.ok("next")["goalAccepted"])
        self.deliver(self.refused)
        self.use("other")
        self.observe()
        self.assertTrue(self.ok("next")["quality"]["allCovered"])
        self.assertFalse(self.ok("next")["goalAccepted"])
        reason = "Only the first run researched the disputed date"
        host["deliveries"] = [{"id": "sent", "request": key, "to": "owner", "state": "delivered", "text": reason}]
        self.host_file.write_text(json.dumps(host))
        self.write("resolve-directive", "--request", key, "--reason", reason, "--unaffected", "--disclosed", "sent")
        self.assertTrue(self.wide()["accepted"])
        self.original("third", "correction", "Check four sources", scope="one", revision="v2")
        self.assertIn(key, [d["id"] for d in self.ok("next")["directiveGaps"]])
        self.use("one")
        self.assertIn(key, [d["id"] for d in self.ok("next")["directiveGaps"]])
        self.deliver(self.refused)
        self.host_file.write_text(json.dumps(host))
        self.assertTrue(self.wide()["accepted"])
        self.begin("later", goal)
        self.assertEqual(self.ok("next")["directiveGaps"][0]["id"], key)
        self.write("resolve-directive", "--request", key, "--reason", reason, "--unaffected", "--disclosed", "sent")
        self.withdraw(self.ok)
        self.use("one")
        self.deliver(self.ok)
        proof.write_text("Only A and B")
        self.assertFalse(self.wide()["accepted"])

    def test_missed_parts_replay_and_replacement_with_pending_ack(self):
        self.start({**self.research, "mandate": "planner"}, self.review, mandates=[self.planner])
        self.assertIn("research only", self.quality("brief", "--task", "dates").stdout)
        role = ("assign-role", "--role", "planner", "--next-action", "Check calendar")
        self.assertIn("unavailable", self.write(*role)["receipt"]["routing"])
        self.write(*role, "--handle-id", "old", "--claim", "calendar", "--evidence", "source.pdf")
        args = ("intake", "--host", "fixture", "--conversation", "old", "--source-ref", "m1", "--part", "a",
                "--scope", "goal", "--revision", "v1", "--intent", "design", "--outcome")
        request = self.write(*args, "Choose a calendar")["receipt"]
        self.assertEqual(self.write(*args, "Choose a calendar")["receipt"], request)
        self.assertIn("conflicting", self.write(*args, "Implement it", reject=True))
        route = ("route", "--request", request["id"], "--role", "planner", "--reason", "Already planned",
                 "--disposition", "attach", "--principal", "owner", "--link", "dates")
        self.assertIn("unavailable", self.write(*route, reject=True))
        self.original("m0", "ruling", "Use UTC", conversation="old", intent="design", outcome="Use UTC")
        for part, outcome in (("a", "Choose a calendar"), ("b", "Choose a timezone")):
            host = self.original("m1", "ruling", "Calendar and timezone", conversation="old", part=part,
                                 intent="design", outcome=outcome)
        page = {"conversation": "old", "after": None, "through": "m1", "complete": False, "messages": ["m1"]}
        host["ranges"] = [page]
        sync = ("intake-sync", "--role", "planner")
        self.host_file.write_text(json.dumps(host))
        self.assertIn("gap", self.ok("reconcile")["intakeRanges"]["planner"])
        self.assertIsNone(self.write(*sync)["receipt"]["cursor"])
        page.update(complete=True, messages=["m0", "missing", "m1"])
        self.host_file.write_text(json.dumps(host))
        self.assertIsNone(self.write(*sync)["receipt"]["cursor"])
        self.assertCountEqual([r["id"] for r in self.ok("next")["intake"]], [request["id"], "range:planner"])
        page.update(messages=["m0", "m1"])
        self.host_file.write_text(json.dumps(host))
        self.assertIsNone(self.write(*sync)["receipt"]["cursor"])
        page.update(messages=["m0", "missing", "m1"])
        host["messages"].append({"id": "missing", "conversation": "old", "parts": {}})
        self.host_file.write_text(json.dumps(host))
        self.assertIn("intake-sync", str(self.ok("reconcile")["intake"]))
        replay = self.write(*sync)["receipt"]
        self.assertEqual(replay["cursor"], "m1")
        self.assertEqual(len(set(replay["requests"])), 3)
        self.assertIn(request["id"], replay["requests"])
        disposition = self.write(*route)["receipt"]
        self.assertEqual(self.write(*route)["receipt"], disposition)
        self.assertIn("before resending", str(self.ok("reconcile")["intake"]))
        ack = ("acknowledge", "--request", request["id"], "--presenter")
        self.assertIn("unconfirmed", self.write(*ack, "old", reject=True))
        replacement = self.write(*role, "--handle-id", "new")["receipt"]
        self.assertEqual(replacement["claims"], ["calendar"])
        self.assertEqual(replacement["evidence"], ["source.pdf"])
        self.assertCountEqual(replacement["pending"], replay["requests"])
        self.assertIn("current assigned", self.write(*ack, "old", reject=True))
        host["deliveries"] = [{"id": "ack", "route": disposition["id"], "to": "old", "presenter": "new", "state": "delivered"}]
        self.host_file.write_text(json.dumps(host))
        self.assertEqual(self.write(*ack, "new")["receipt"]["ack"], "ack")
        self.assertTrue(self.write(*ack, "new")["unchanged"])
        self.assertEqual(len(self.ok("next")["intake"]), 2)
        self.plan({**self.research, "request": request["id"]}, self.review, mandates=[self.planner])
        self.ok("sync", seen=False)
        self.enter()
        self.observe()
        self.assertIn("implementation request", self.refused("reserve", "--task", "dates"))
