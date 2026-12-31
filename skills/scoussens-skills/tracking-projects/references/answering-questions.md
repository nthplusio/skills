# Answering questions before they reach the owner

The owner's time is the scarcest resource on the project. A question reaches
the owner only after the sources have been checked and could not settle it.

## The source ladder

The owner sets the sources and their order once, and the record states them
under **How open questions get answered**. Ask the owner for the ladder when
the record does not have one yet. A typical ladder is:

1. Meeting recordings and transcripts, such as Thenact or Wispr Flow. These
   carry the decisions people actually made.
2. The design reference: a prototype, mockups, or a spec app.
3. The existing applications' code.
4. When necessary: the databases, **read only** and SELECT-only.

Never ask other people directly unless the owner's rule allows it. When the
owner says a person is no longer asked, record the rule with its date.

## Route each question

1. **The editor can decide it:** the question is reversible and in scope,
   and choosing either way does not change what the owner asked for. Decide
   it, act on it, and record it in the ledger with `decisions.py add --kind
   decided`, the choice in `--question`, and a `--why` that opens "Decided by
   me:" and says why it is reversible.
2. **Otherwise, research it.** Start one research thread or subagent per
   question, with read-only access, using the brief below. Use a
   high-reasoning mode when the harness offers one.
3. **The sources settle it:** record the answer with `decisions.py add --kind
   decided`, the answer in `--question`, and a `--why` that opens "Research:"
   and says what settled it. Put its citations in the notes file from
   `decisions.py notes <id>`. It
   is open to the owner's veto. Send the answer to the lanes it affects.
4. **The sources do not settle it:** add an ask to the ledger with
   `decisions.py add` and its field flags: the research's recommendation, why
   it is asked, where things stand, the options and the tradeoff, with each
   thing it holds up as `--block`. Put the sources checked in the notes file
   from `decisions.py notes <id>`. A question goes to the owner even when research
   could not recommend anything; say why in `--no-recommendation`.

Several questions can be researched at once. Track each research thread in
**Lane work** until it reports. [`decisions.md`](decisions.md) gives every
ledger command.

## Research brief

Give each research thread this brief, filled in:

```text
Question: <the question, in plain words>
Context: <what exists today and why it is a question; links to the record item>
Sources, in this order: <the ladder, with the specific meetings, files, apps,
  or tables to start from>
Rules: read only. SELECT-only queries. Do not contact anyone. Do not edit the
  record or any branch.
Return the findings to <editor> through <configured report route>. If the
  calling agent receives your final result directly, use that result.
Include:
  - the question
  - the recommendation, outcome first
  - why, and the tradeoff it accepts
  - citations: file:line; meeting, timestamp or cue, and a short quote; or the
    query and its counts
  - confidence: settled by a source, or a judgment
  - if no source settles it: exactly what the owner must decide, with the
    options
```

## Turning a research reply into a ledger entry

- Copy citations exactly. Do not upgrade "a judgment" to "settled".
- Write the fields for the owner, not for the researcher. Remove
  jargon and give the outcome first. The citations and the rest of the
  research go in the notes file.
- When research changes an earlier recommendation, say so: "Changed after the
  full transcript: …".
