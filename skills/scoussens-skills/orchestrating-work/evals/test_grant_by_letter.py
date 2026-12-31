"""A permission given by a card's letter: the grant stored on an option is recorded from the owner's verified answer,
exactly as the owner's typed Allow line would be, and from nothing else."""

import json
import time
from datetime import datetime, timedelta, timezone
import unittest

import test_acceptance
import test_claude_messages
import test_harness_neutral
import test_intake
from test_run import ago, filed
import decisions  # test_run puts the skill's scripts on the path
import lifecycle
import presentation

LATER = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(timespec="seconds")
GRANT = {"action": "push", "target": "feature", "until": LATER}


def permission_card(grant=GRANT, block="one/dates"):
    """The arguments that save a card whose first option gives a grant and whose second gives none."""
    return ("submit", filed({
        "template": "approval", "question": "May the lead push the branch?", "why": "Nothing covers it yet.",
        "now": "The branch is ready.", "no_recommendation": "It is your call.", "blocks": [block],
        "options": [{"text": f"Push {grant['target']} once.", "grant": grant}, {"text": "Hold."}]}))


def records_only(ledger):
    """Turn the run's ledger into version 8, the only one with a place for a grant. D1 is a closed question."""
    ledger("import", "--kind", "ask", "--question", "Which editor?", "--withdrawn", "Settled", "--at", ago(5))
    ledger("migrate")


class Letters:
    """Each reader of a conversation runs these. ask() shows the card; say() sends the owner's words and returns the
    message's ID; reply() records them."""

    def effect(self, call=None, target="feature"):
        return (call or self.ok)("effect", "--intend", "push", "--target", target, *self.writer())

    def grants(self):
        path = self.workspace / "lifecycle.json"
        return json.loads(path.read_text())["grants"] if path.exists() else []

    def typed(self, words, *flags):
        return self.ok("grant", "--source-channel", "owner-direct", "--authenticated", "--principal", self.principal,
                       "--source-ref", self.say_line(words), *flags, *self.writer())

    def test_the_letter_records_the_grant_a_typed_line_would(self):
        self.ask()
        self.effect(call=self.refused)
        ref = self.say_line("D2a")
        given = self.reply_to(ref, "D2a")["grant"]
        self.assertEqual((given["source"]["channel"], given["source"]["ref"]), ("owner-direct", ref))
        self.assertEqual(self.effect()["operation"]["grant"], given["id"])
        self.assertIn("no authenticated grant", self.effect(call=self.refused, target="other"))
        typed = self.typed(f"Allow push on feature for goal {self.goal} until {LATER}",
                           "--action", "push", "--target", "feature", "--until", LATER)["grant"]
        same = ("principal", "action", "target", "scope", "effect", "validUntil", "revoked")
        self.assertEqual({k: given[k] for k in same}, {k: typed[k] for k in same})
        for key in ("goal", "scope"):
            self.assertEqual(given["source"]["observation"]["permission"][key], typed["source"]["observation"]["permission"][key])
        self.reply_to(ref, "D2a")
        self.assertEqual(len(self.grants()), 2)  # recording the same answer twice keeps one

    def test_an_option_without_a_grant_gives_none(self):
        self.ask()
        self.assertNotIn("grant", self.reply_to(self.say_line("D2b"), "D2b"))
        self.assertEqual(self.grants(), [])
        self.effect(call=self.refused)

    def test_a_typed_revoke_ends_it_and_recording_the_answer_again_does_not_restore_it(self):
        self.ask()
        ref = self.say_line("D2a")
        given = self.reply_to(ref, "D2a")["grant"]["id"]
        self.typed(f"Revoke {given} for goal {self.goal}", "--revoke", given)
        self.reply_to(ref, "D2a")
        self.assertIn("was revoked", self.effect(call=self.refused))

    def test_a_typed_prohibition_wins(self):
        self.ask()
        self.reply_to(self.say_line("D2a"), "D2a")
        self.typed(f"Deny push on feature for goal {self.goal}", "--action", "push", "--target", "feature", "--deny")
        self.assertIn("prohibited push", self.effect(call=self.refused))


class AmpLetters(Letters, test_intake.CardFixture):
    principal = "owner"

    def setUp(self):
        super().setUp()
        records_only(self.ledger)
        self.said = []

    def ask(self, grant=GRANT):
        self.ledger(*permission_card(grant))
        self.said.append(self.present("D2"))

    def say_line(self, words):
        ref = f"M-{len(self.said)}"
        self.said.append(self.answer(words, protocolMessageID=ref))
        self.publish(*self.said)
        self.enter()
        return ref

    def reply_to(self, ref, words, call=None):
        return (call or self.ok)("reply-card", "--part", "D2", "--source-ref", ref, "--principal", "owner", "--text", words,
                                 *self.writer())

    def test_an_edited_or_relayed_answer_gives_nothing(self):
        self.ask()
        ref = self.say_line("D2a")
        original = self.said[-1]
        for change in ({"relay": True}, {"meta": {**original["meta"], "fromUserID": "other"}}):
            with self.subTest(change):
                self.publish(self.said[0], {**original, **change})
                self.reply_to(ref, "D2a", call=self.refused)
        self.publish(*self.said)
        self.reply_to(ref, "D2a")
        self.effect()
        self.publish(self.said[0], {**original, "editedAt": ago(0), "protocolMessageVersion": 2})
        self.effect(call=self.refused)

    def test_a_saved_file_beside_a_readable_conversation_gives_nothing(self):
        self.ask()
        self.say_line("Hello")
        self.record_answer("D2a", key="D2", where="M-saved", at=(at := ago(0)))
        self.host, self.host_file = "Amp", self.root.parent / f"{self.root.name}-saved.json"
        self.addCleanup(self.host_file.unlink)
        entry = next(e for e in decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"] if e["id"] == "D2")
        test_intake.SavedFile.save_file(self, self.host, "D2a", at, "planner", kind="ruling", purpose="design", decision="D2",
                                        choice="a", card=presentation.revision(entry))
        why = self.refused("link-ruling", "--decision", "D2", "--purpose", "design", "--conversation", "planner",
                           "--source-ref", "M-saved", "--principal", "owner", *self.writer())
        self.assertIn(f"Allow push on feature for goal {self.goal}", why)
        self.assertEqual(self.grants(), [])

    def test_a_grant_changed_in_the_record_after_the_answer_gives_nothing(self):
        self.ask()
        self.reply_to(self.say_line("D2a"), "D2a")
        path = self.root / ".nthplusio-skills/decisions/D2.json"
        record = json.loads(path.read_text())
        record["ask"]["options"][0]["grant"]["target"] = "main"
        path.write_text(json.dumps(record))
        for target in ("feature", "main"):
            self.effect(call=self.refused, target=target)

    def test_a_later_ruling_that_supersedes_the_answer_ends_the_grant(self):
        self.ask()
        self.reply_to(self.say_line("D2a"), "D2a")
        self.ledger("import", "--kind", "ask", "--question", "Push now?", "--ruling", "Not yet", "--where", "M-9", "--at", ago(0))
        self.ledger("supersede", "D2", "--by", "D3", "--reason", "Changed", "--drop-open")
        self.effect(call=self.refused)

    def test_a_link_to_an_answer_the_ledger_already_holds_records_the_grant(self):
        self.ask()
        ref = self.say_line("D2a")
        self.record_answer("D2a", key="D2", where=ref, at=self.said[-1]["createdAt"])
        self.effect(call=self.refused)
        done = self.ok("link-ruling", "--decision", "D2", "--part", "D2", "--purpose", "design", "--source-ref", ref,
                       "--principal", "owner", *self.writer())
        self.assertEqual(self.effect()["operation"]["grant"], done["grant"]["id"])


class ClaudeLetters(Letters, test_claude_messages.ClaudeSession):
    principal = "local-user"
    cards = test_claude_messages.ClaudeCards
    ledger, show, deliver, reply = cards.ledger, cards.show, cards.deliver, cards.reply

    def setUp(self):
        super().setUp()
        records_only(self.ledger)

    def ask(self):
        self.ledger(*permission_card())
        self.ledger("render")
        self.ok("review-decisions", "--impact", "Check the dates", "--area", "R1", "research", "dates")
        self.claim = self.ok("claim-card", "--decision", "D2", *self.writer())["receipt"][0]["id"]
        self.deliver(self.show(self.ledger("card", "D2")))

    def say_line(self, words):
        ref = self.say(words)
        self.enter()
        return ref

    def reply_to(self, ref, words):
        return self.reply(ref, words, part="D2")


class Adapter(test_acceptance.GoalRuns):
    """A harness whose own adapter supplies the owner's original messages, and may not say which option they pick."""

    def setUp(self):
        super().setUp()
        self.begin("one")
        records_only(self.ledger)

    ledger = test_intake.CardFixture.ledger

    def answered(self, words, grant=GRANT, **permission):
        self.ledger(*permission_card(grant))
        self.ledger("render")
        self.ledger("shown", "D2", "--where", "reply 1", "--at", ago(0))
        entry = next(e for e in decisions.load(self.root / ".nthplusio-skills/decisions.json")["entries"] if e["id"] == "D2")
        if grant["until"] != LATER:
            time.sleep(max(0, (datetime.fromisoformat(grant["until"]) - datetime.now(timezone.utc)).total_seconds()))
        self.original("M-1", "ruling", words, decision="D2", card=presentation.revision(entry), at=ago(0), purpose="design",
                      **permission)
        return self.ok("reply-card", "--source-ref", "M-1", "--principal", "owner", "--text", words, *self.writer())

    def push(self, call):
        return call("effect", "--intend", "push", "--target", "feature", *self.writer())

    def test_the_owners_whole_reply_picks_the_option_when_the_adapter_names_none(self):
        given = self.answered("D2a")["grant"]["id"]
        self.assertEqual(self.push(self.ok)["operation"]["grant"], given)

    def test_a_reply_with_a_condition_gives_nothing(self):
        self.assertNotIn("grant", self.answered("D2a, but only after the tests pass"))
        self.push(self.refused)

    def test_an_answer_after_the_permission_ended_records_the_ruling_and_no_grant(self):
        soon = (datetime.now(timezone.utc) + timedelta(seconds=3)).isoformat()
        done = self.answered("D2a", {**GRANT, "until": soon})
        self.assertIn("has passed", done["noGrant"])
        self.assertNotIn("grant", done)
        self.push(self.refused)


class NoReader(test_harness_neutral.Unobserved):
    harness = "Codex"

    def setUp(self):
        super().setUp()
        self.goal = json.loads((self.workspace / "parent.json").read_text())["goal"]
        records_only(self.decide)
        self.decide(*permission_card({"action": "push", "target": "feature"}))
        self.settle()
        self.line = f"Allow push on feature for goal {self.goal}"

    def test_a_letter_is_refused_and_the_typed_line_still_grants(self):
        self.assertIn(self.line, self.claim("D2", call=self.refused_claim))
        self.decide("shown", "D2", "--where", "message-1")
        self.decide("answer", "D2", "--ruling", "yes", "--choice", "a", "--source", "owner", "--where", "message-2")
        self.settle()
        self.assertIn(self.line, self.link("D2", call=self.refused))
        effect = ("effect", "--intend", "push", "--target", "feature")
        self.refused(*effect, *self.writer())
        self.original("message-3", "grant", self.line, action="push", target="feature", effect="allow")
        self.env["ORCHESTRATE_OBSERVATIONS"] = str(self.host_file)
        self.ok("grant", "--source-channel", "owner-direct", "--authenticated", "--action", "push", "--target", "feature",
                "--source-ref", "message-3", "--principal", "owner", *self.writer())
        self.ok(*effect, *self.writer())

    def refused_claim(self, *args):
        """claim() reads a receipt from what it is given; a refusal has only its words."""
        return {"receipt": [{"id": self.refused(*args)}]}


class Terms(unittest.TestCase):
    def test_a_card_offers_every_guarded_action_but_a_transfer(self):
        offered = decisions.schema()["$defs"]["grant"]["properties"]["action"]["enum"]
        self.assertEqual({*offered, "transfer"}, {*lifecycle.GUARDED})


if __name__ == "__main__":
    unittest.main()
