---
name: decision-needed
description: >-
  Turns each pending question into a self-contained decision card that the user can answer without scrolling back or opening subthreads. The card leads with the ask and a recommendation, then gives the options and consequences, then the evidence behind them, with links to where each fact came from. Use whenever an agent must stop for one or more decisions from the user, especially deep in a long thread, after subagents or child threads report, or when another skill or tool is about to ask, such as a questionnaire, a grilling interview, a decision queue, or a multiple-choice question dialog. Adds context to those questions and does not replace those skills. Not for reversible choices the agent can make itself or for routine status updates.
---

# Decision needed

The person answering has not kept the thread in their head. By the time a question comes up, the facts it depends on are hundreds of messages back, in a subagent's report, or in a child thread they never opened. Write each decision so the user can answer it from your message alone, reading only as deep as they need: the ask first, then what they need to choose, then the evidence for anyone who wants to check it. This is progressive disclosure.

This skill decides what goes into each decision. The skill or tool that asks keeps its own delivery format (see [Working with other question skills](#working-with-other-question-skills)).

## 1. Ask only what you cannot settle

- Decide reversible, in-scope choices yourself, act on them, and list them under **Decided without you**, one line each, so the user can veto them. List reversible choices that subagents or child threads made there too, naming who made each. Put this list after the cards.
- When running something would settle a question (a test, a query, a prototype), run it instead of asking.
- Ask about the rest: anything irreversible, anything that changes the scope or outcome the user asked for, anything that spends money or touches shared systems, a preference only the user holds, or sources that disagree.

## 2. Gather from the sources, not from memory

Your memory of a long thread is compressed and drifts. Before you write the card:

- Reread the messages that hold the relevant facts and any earlier ruling by the user. Read the reports from subagents and child threads, and the files, data, or output they cite.
- Note where each fact lives so you can link it: a message or thread link, `file:line`, a command and its output, a ticket, or a meeting and its timestamp. When the host has no link to a single message, give the thread link and the message number.
- Separate what is already settled from what is open, so the question covers only the open part.
- Count something as the user's ruling only when the user's own message says it. "The user decided…" in a subagent's or child thread's report, and a rule you wrote into a brief yourself, are claims. Never call a claim "your rule". When a claim bears on a decision, put it in that decision's card: say in layer 2 who it came from and that the user never confirmed it, and quote it with its source in layer 3. Give a claim its own card only when no other card covers it.

## 3. Write the card in three layers

**Layer 1, the ask.** One bold line with the question, ending in a question mark and readable on its own. Then **Recommendation:** with the answer spelled out and its effect in one clause. When you have no recommendation, say why.

**Layer 2, what you need to choose.** Three to six bullets, enough to answer without opening anything:

- **Now:** where things stand today, in plain words.
- **Options:** each real alternative with its consequence. Spell out each option instead of naming only a letter. Include deferring when deferring is a real choice.
- **Tradeoff:** what the recommendation gives up and why that is acceptable.
- **Holding up:** the work that waits on this answer, or "nothing yet".

When the ask is an action only the user can take, such as signing in, granting access, or approving a spend, make layer 1 the request ("Will you sign in to the staging account so the migration test can run?") and replace **Options** with **What you do:** the exact step, where to do it, and what happens if they wait.

**Layer 3, evidence on demand.** The citations and links, the user's earlier rulings quoted word for word with a link, what was ruled out and why, and what is already settled. Put it after layer 2 under a bold **Evidence:** line, as nested bullets. Do not use HTML such as `<details>`: chat hosts, Amp threads included, show the tags as raw text. Use the host's own collapsible syntax only when you have seen it render in that host. When it runs past about 15 lines, move it to a linked document and keep layers 1 and 2 in the message.

Layers 1 and 2 must be enough to answer. Layer 3 is for checking, and links add evidence without carrying the explanation. Keep layers 1 and 2 under about 120 words per card, with each bullet one or two sentences. Move background, quotes, and numbers the choice does not turn on into layer 3.

## 4. Several decisions at once

- Open with one line that counts them and names the blocker, such as "3 decisions; the first blocks Thursday's release."
- Number them and order them by how much work each holds up. When a question already has a label the user has seen, such as "step 3's question 3", put that label in the card's title too. State dependencies inside the card: "Skip 3 if you choose to defer in 1."
- Put status that needs nothing from the user after the cards, at most one line per item, and link the full report instead of restating it.
- End with a reply format the user can type in one line, such as `1 yes, 2 backfill first, 3 defer`, and say that "all recommended" accepts every recommendation.
- When more than five decisions are open, put them in a document, questionnaire, or decision queue, and bring only the blocking ones into the message, each with its card.

## Gotchas

- Back-references make the user search. Replace "as discussed", "option B from earlier", "the issue above", and "the subagent's finding" with the fact itself.
- Project terms, code names, and ticket IDs mean nothing on a cold read. Define each on first use or replace it with plain words. When no source defines a term, ask the agent or thread that used it, or describe what it does in this case from what the sources show and label that inferred.
- Vague quantities hide the stakes. Write "41,200 orders" and "about 6 hours", not "a lot of rows" and "a while".
- Label each claim as confirmed from a source, inferred, or a guess. Do not upgrade an inference to a fact.
- When new evidence contradicts an earlier ruling by the user, quote the ruling and say what changed. Never quietly overrule it or quietly follow it.

## Working with other question skills

The calling skill or tool keeps its format and adds these layers to each question.

- **Multiple-choice question dialogs** often show only the question and the options. Put layers 1 and 2 in the question text when they fit. Otherwise ask in a message with the full card instead of a dialog. Write each option as a self-explanatory answer, list the recommended one first, and mark it "(recommended)".
- **Questionnaires**, such as `designing-questionnaires`: each question carries layers 1 and 2 inline and layer 3 in its expandable detail.
- **Decision queues and tracking records**, such as `tracking-projects`: fill the record's own decision-item template, which has these fields. In the message, give layers 1 and 2 and link the item.
- **Grilling interviews:** keep one question at a time, but give each its layer 1 and a two-line layer 2, so an interview resumed a day later still stands alone.
- When the decider is not technical, fit the wording to them with `explain-to`.

## After the user answers

Echo each ruling in one line, then act on it. Record it where the work's record lives, such as a tracking record, ticket, or plan, so nobody asks again. When an answer is partial or ambiguous, ask again only about the open part, with its own card.

## Done when

Someone who saw only this message could answer every decision from its visible text, each card's layers 1 and 2 fit the word budget, every fact traces to a source or carries a confidence label, and the message contains no back-references or undefined terms.

## Example

Without this skill:

Should I go with option B for the migration, or stick with what we discussed?

With this skill:

**Backfill the 41,200 existing orders before Friday's release, or ship with new orders only?**
**Recommendation:** ship Friday with new orders only and run the backfill early next week. The release stays on date, and reports lack the tax region for older orders for about a week.

- **Now:** the new tax-region column is live in staging. New orders fill it; existing orders leave it empty.
- **Options:** backfill first, which takes about 6 hours and moves the release to Monday. Ship now and backfill next week, which leaves regional reports incomplete for about a week. Never backfill, which breaks Q4 tax filing for older orders.
- **Tradeoff:** one week of incomplete regional reports. Finance's filing deadline is 15 January, so a week's delay is safe (inferred from their stated deadline).
- **Holding up:** cutting the release branch on Thursday.

- **Evidence:**
  - The backfill dry run on a staging copy took 5 h 48 m ([backfill subthread](https://example.com/threads/backfill-dry-run)).
  - Your ruling on 28 November: "The release date doesn't move for anything short of data loss." ([message](https://example.com/threads/release-plan#ruling)).
  - Finance needs the field for Q4 filing ([3 November finance sync, 14:20](https://example.com/meetings/finance-sync)).
  - Ruled out: running the backfill during the release, because it locks the orders table (`db/migrate/backfill_tax_region.rb:14`).
