"""No run starts on a goal the owner has not approved. defining-goals writes the goal file this reads."""

import os
from types import SimpleNamespace

import goal as goal_file
import intake
from persistence import Refusal

NAME = "goal.json"


def originals(writer, since):
    """(host, the owner's messages) when this command can read the lead's own conversation, else (None, None)."""
    import claude_messages

    host = intake.lead_host(SimpleNamespace(lead={"handle": writer}))
    if host == intake.CLAUDE:
        return host, claude_messages.conversation(writer, intake.TYPIST)[0]
    if host == "Amp":
        return host, intake.amp_originals(writer, os.getenv("AMP_USER_ID"), since)[0]
    return None, None


def require(workspace, plan, writer):
    """The approval to keep with the goal record. Refuses a plan whose goal or checks the owner did not approve."""
    path = workspace / NAME
    try:
        approved = goal_file.load(path)
    except goal_file.GoalError as err:
        raise Refusal(f"{err}. A new goal needs the owner's approval before a run starts: load defining-goals, "
                      f"write {path} and show the owner its page") from None
    faults = goal_file.problems(approved)
    if why := "; ".join(faults) or goal_file.approval_problem(approved):
        raise Refusal(f"{path} is not an approved goal: {why}")
    wanted = {"goal": approved["request"]["text"], "acceptanceCriteria": [c["text"] for c in approved["criteria"]]}
    for key, value in wanted.items():
        if plan.get(key) != value:
            raise Refusal(f"plan.{key} differs from the goal the owner approved. Copy it from {path}, or change the goal "
                          "there and get the new page approved")
    if left := [o["topic"] for o in approved["open"] if o["topic"] not in (plan.get("decisionAreas") or [])]:
        raise Refusal(f"plan.decisionAreas leaves out what the owner was told is decided later: {', '.join(left)}")
    line, shown = goal_file.approval_line(approved), approved["shown"]["at"]
    host, messages = originals(writer, shown)
    source = approved["approval"]["where"]
    if host:
        found = [m for m in messages if m["author"] and m["control"] and goal_file.approves(m["text"], line)
                 and intake.moment(m["at"]) >= intake.moment(shown)]
        if not found:
            raise Refusal(f"no message from the owner in this conversation says {line!r} on its own since the page was "
                          f"shown. Run goal.py page {path} again, send it, and wait for that reply")
        source = found[-1]["id"]
    content = {key: value for key, value in approved.items() if key not in goal_file.RECORDS}
    return {"code": goal_file.code(approved), "source": source, "words": approved["approval"]["words"],
            "at": approved["approval"]["at"], "verifiedBy": host, "goal": content}


def limits(record):
    """What the approved goal rules out and when to stop trying, from a goal record. None for a goal without them."""
    content = ((record or {}).get("approval") or {}).get("goal")
    return content and {"excludes": content["excludes"], "stopRules": content["stopRules"]}
