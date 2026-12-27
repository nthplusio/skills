# nthplusio skills pack

The shared language every skill in this pack uses to describe who decides, who does the work, and how work is handed out, independent of any one agent harness.

## Language

### People and agents

**Owner**:
The person whose work a skill serves, and who grants authority, answers asks, and approves closures.
_Avoid_: user, principal, human, work owner

**Delegate**:
An agent that can be handed an assignment, addressed independently, and revisited later, such as a conversation the harness keeps.
_Avoid_: work owner, owner kind, session, thread (native names belong to the harness)

**Helper**:
An agent that does bounded work inside one assignment and returns a single result to whoever started it.
_Avoid_: subagent (a native name belongs to the harness)

### Coordinated work

**Lead**:
The agent that coordinates a run for the **Owner**: it plans tasks, assigns each to a **Worker**, settles decisions within its authority, and routes the rest to the **Owner**.
_Avoid_: orchestrator, coordinator, manager

**Worker**:
The agent currently assigned a task by a **Lead**, either a **Delegate** or a **Helper**; a task has one **Worker** at a time, and one **Worker** may hold several tasks.
_Avoid_: task owner, assignee, owner, discussion owner

**Follow-up**:
Work a run leaves for after it ends, handed to an **Assignee** outside the run.
_Avoid_: leftover, todo

**Assignee**:
The person or ticket responsible for a **Follow-up** once the run is over; a **Follow-up** without one is unassigned, not the **Owner**'s by default.
_Avoid_: follow-up owner, owner

**Seat**:
A named kind of job in a **Run**, such as general work, judgment, verification or leading, which the **Owner**'s settings map to a model and effort.
_Avoid_: role, job class, profile, tier

**Primary**:
The model and effort each **Seat** uses by default.
_Avoid_: main profile, default profile

**Backup**:
The model and effort a **Seat** switches to after its **Primary** hits a confirmed usage limit; a **Seat** without one waits instead.
_Avoid_: fallback, backup profile, backup role

**Eligibility**:
Whether a task may start now, either on a new **Worker** or on a named one that is free; when it may not, the first reason why.
_Avoid_: preflight, launch gate, readiness

### Goals and results

**Goal**:
What the **Owner** asked for, kept open across runs until it is delivered or the **Owner** cancels it.
_Avoid_: request, objective, mission

**Run**:
One stretch of work a **Lead** does toward a **Goal**, which ends when its **Result** is written; a **Goal** may take several **Runs**.
_Avoid_: session, job, iteration

**Continuation**:
A new **Run** toward the same **Goal**, started when the **Owner** asks for more after an earlier **Run** ended or was replaced; it links back to the earlier **Run** and keeps its constraints.
_Avoid_: follow-on run, rerun, resumed run

**Outcome**:
One intended, checkable part of a **Goal**, traced to an observable check before work starts.
_Avoid_: objective, deliverable, result

**Handoff**:
The report a **Worker** sends its **Lead** when a task is finished, partial or blocked.
_Avoid_: result, final message, report

**Result**:
The record of what a run actually delivered against its **Outcomes**, written back in place of the plan once the work is verified.
_Avoid_: outcome, summary, retrospective

### Decisions

**Decision**:
One choice a run has to make, kept in the ledger as either an **Ask** or a **Decided** choice.
_Avoid_: question, choice, issue

**Ask**:
A **Decision** the **Lead** routes to the **Owner**; work that depends on it waits for a **Ruling**.
_Avoid_: question, open decision, decision request

**Decided**:
A **Decision** the **Lead** settles within its authority and shows the **Owner** once; it stands unless the **Owner** gives a **Veto**.
_Avoid_: lead decision, auto-decision, assumption

**Ruling**:
Any answer the **Owner** gives on a **Decision**, whether it answers an **Ask** or is a **Veto** of a **Decided** choice.
_Avoid_: answer, resolution, owner decision

**Veto**:
A **Ruling** that overturns a **Decided** choice.
_Avoid_: override, rejection

**In force**:
Said of a **Decision** that work may rest on: an **Ask** with a **Ruling**, or a **Decided** choice that still stands, until another **Decision** **Supersedes** it.
_Avoid_: current, active, valid

**Claimed**:
Said of a **Decision** whose card is held for sending, with its wording fixed and its delivery to the **Owner** not yet confirmed.
_Avoid_: shown, sent, pending

**Supersede**:
To replace an earlier **Decision** with a new one when the **Owner** changes their mind; the earlier **Decision** and its **Ruling** stay in the ledger as history.
_Avoid_: amend, overwrite, reopen, revise
