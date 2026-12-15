---
name: decision-needed
description: >-
  Turns every question put to the user into a self-contained decision card, ask and recommendation first, then why it is asked, options traced through an example, and linked evidence. Records each in a ledger, shows it once, then counts open and blocking ones in one line. Use before sending any message that asks the user to choose, approve, or confirm, such as a reply ending in "Waiting on you", "still open", or "Reply in the form", an "I recommend X" that waits for a yes, a list of open decisions, a reminder of earlier asks, suggested replies that answer a choice, or a turn that ends waiting on input. Also use when the user asks "what are the open decisions", says they need more context to decide, or asks for the decisions skill. Once loaded, apply it to every later ask in the thread. Adds context to questionnaires, grilling interviews, decision queues, and multiple-choice dialogs without replacing them. Not for reversible choices the agent can make itself or updates that ask nothing.
---

# Decision needed

The user has not kept the thread in their head: the facts behind a question sit hundreds of messages back or in a report they never opened. Write each decision so they can answer from your message alone, reading only as deep as they need: the ask, then what they need to choose, then the evidence. Show each card once; a ledger records it, and later replies count the open decisions in one line.

## Check every message before you send it

Once this skill is loaded, check every message before you send it. It holds an ask when it asks the user anything, lists what is "Waiting on you" or "Still open", recommends something and waits for a yes ("I'd keep it"), says how to reply, reminds the user of an earlier ask, offers suggested replies that answer a choice, or ends waiting on their input. A new or changed ask gets its full card; an ask already shown gets only the summary line. Offer suggested replies that answer a choice only beside its card.

Never shrink an open decision to a one-line label such as "**The two detail column names.** I'd keep them." A label with a recommendation asks the user to rule on what they cannot see. The summary line asks nothing: it counts and points at where the full cards are. So a later reply names no title, letter, or recommendation of an open decision.

If you are about to offer "use the decisions skill" or "I need more context" as a suggested reply, the message failed this check.

## Keep the ledger

Run `python3 -B <this skill>/scripts/decisions.py <command>`; [references/ledger.md](references/ledger.md) gives the flags, the summary line's forms, and what to do on a refusal. Every skill records owner decisions in one ledger per repository, `.nthplusio-skills/decisions.json` at its root, which the script uses when you pass no `--ledger`.

- **Before you ask**, run `list`, so you never ask again what is open or answered. Write the card, then `add` it with its options, recommendation, and one `--block` per piece of work that waits on the answer. Put the id it prints, such as `D4`, in the card's title.
- **The first time**, show the full card, then run `shown D4 --where` with a link to the reply, or the thread link and message number.
- **In every later reply in a thread where the open cards were shown**, run `summary` and give its line once, exactly as printed, never retyped or reformatted. Add no card, no titles, no "still waiting on" paragraph.
- **Show a card again** only when the user asks to see the decisions; when its question, options, recommendation, or card changed, which you record with `edit`; or when it was shown somewhere else, as in a new thread: `list --not-shown-in <this thread's id> --json` returns those cards, and `list --unshown --json` the cards never shown. Mark each `shown` again.
- **Choices made without asking**, yours or a subagent's, go in the same ledger with `add --kind decided` and a one-line card: what was chosen, by whom, and why. Show that line once under **Decided without you**, after any cards, and mark it shown; afterwards the summary line counts it.
- **When the user answers**, record their own words, unedited, with `answer` and `--where` naming their message; echo the ruling in one line and act. Record a veto with `veto` the same way and undo the choice. For a partial answer, record it and `add` a new ask for the unclear part. `withdraw` an ask that stops mattering.
- **After a compaction or in a new session**, run `list` and read the rulings before you ask anything.
- **Give the user a page.** After each change, run `render`. Where the harness can publish a page or artifact the user can open, publish the `decisions.md` it writes and record its address with `publish` so the summary line links it.

**Without files**, as in a chat-only bundle, the message that holds a card is its home. Title decisions D1, D2. Later replies give the counts in one line and name the message holding the cards, as in "Decisions: 2 open, 1 blocking (D1 holds the release); 1 decided without you, 0 not yet shown; cards in my message of 14 December, 10:05." With nothing open, keep the standing count: "Decisions: none open; 1 decided without you, …". The other rules hold.

## 1. Ask only what you cannot settle

- Decide reversible, in-scope choices yourself, act on them, and record them as choices made without asking.
- When a test, query, or prototype would settle a question, run it instead of asking.
- Before asking about an edge case, find one concrete input that produces it, such as two rules that both match `polaris/positions_20261208.csv`. When you cannot, say in one line that the case cannot happen.
- Trace where the question came from: the user's request, a document the user approved (a proposal, spec, or tracker), a finding, or your own brief to a subagent. Search those documents before you call it new or unrequested. When it exists only because you or a subagent widened the scope, drop the extra scope or decide it yourself.
- Ask about the rest: anything irreversible, anything that changes the scope or outcome the user asked for, anything that spends money or touches shared systems, a preference only the user holds, or sources that disagree.

## 2. Gather from the sources, not from memory

Your memory of a long thread drifts. Before you write the card:

- Reread the messages that hold the facts and the user's earlier rulings, including those in the ledger, and the reports, files, data, or output that subagents and child threads cite.
- Note where each fact lives so you can link it: a message link, `file:line`, a command and its output, a ticket, or a meeting and its timestamp. When the host cannot link one message, give the thread link and the message number.
- Separate what is settled from what is open, so the question covers only the open part.
- Count something as the user's ruling only when the user's own message says it. "The user decided…" in a subagent's report, or a rule you wrote into a brief, is a claim; never call it "your rule". Put it in the card it bears on: in layer 2 say who it came from and that the user never confirmed it, and quote it with its source in layer 3.

## 3. Write the card in three layers

**Layer 1, the ask.** One bold line with the question, ending in a question mark and readable on its own. Then **Recommendation:** with the option's letter, the answer spelled out, and its effect in one clause, as in "**Recommendation:** (b) ship Friday and backfill next week". When you have no recommendation, say why.

**Layer 2, what you need to choose.** Four to seven bullets, enough to answer without opening anything:

- **Why it's asked:** what made this a question, and who raised it: a conflict, such as "two files now claim S3's one ID", a request, a finding, your own brief, or a subagent's suggestion.
- **Now:** where things stand today.
- **Example:** one real or realistic input, such as a file name, row, or request, traced through each option by its letter. Include it whenever the options change what happens to data, files, or people; skip it only for yes-or-no approvals of a fixed action.
- **Options:** one nested bullet per real alternative, labeled (a), (b), (c), restarting at (a) in every card, each with its consequence. Spell out the option after its letter every time. A yes-or-no question gets letters too, such as (a) approve and (b) hold, and deferring gets its own when it is a real choice.
- **Tradeoff:** what the recommendation gives up and why that is acceptable.
- **Holding up:** each `--block` name in backticks, exactly as passed, with the work that waits, or "nothing yet".

When the ask is an action only the user can take, such as signing in, granting access, or approving a spend, make layer 1 the request ("Will you sign in to the staging account so the migration test can run?") and replace **Options** with **What you do:** the exact step, where to do it, and what happens if they wait.

**Layer 3, evidence on demand.** Citations and links, the user's earlier rulings quoted word for word with a link, what was ruled out and why, and what is settled. Put it after layer 2 under a bold **Evidence:** line, as nested bullets. Do not use HTML such as `<details>`: chat hosts, Amp threads included, show the tags as raw text. Past about 15 lines, move it to a linked document.

Layers 1 and 2 must be enough to answer; links add evidence, not explanation. Keep them under about 120 words per card, or 160 with an **Example**, and move what the choice does not turn on into layer 3.

## 4. Several decisions at once

- Open with a count, such as "3 decisions; the first blocks Thursday's release", order them by what each holds up, and state dependencies inside the card: "Skip D3 if you choose to defer in D2."
- Put status that needs nothing from the user after the cards, one line per item.
- End with a one-line reply format, id plus letter, such as `D1b, D2a`, and say that "all recommended" accepts every recommendation. Take the answer in whatever shape the user gives it.
- With more than five open, the rendered ledger is their document: show the blocking cards and link it for the rest, marking those shown with `--where` naming its published address.

## Gotchas

- Back-references make the user search. Replace "as discussed", "option B from earlier", "the issue above", and "the subagent's finding" with the fact itself. A letter from an earlier message is a back-reference.
- Project terms, code names, and ticket IDs mean nothing on a cold read. Define each on first use or use plain words; when no source defines one, describe what it does here and label that inferred.
- Vague quantities hide the stakes. Write "41,200 orders" and "about 6 hours", not "a lot of rows" and "a while".
- Label each claim as confirmed from a source, inferred, or a guess.
- When new evidence contradicts an earlier ruling by the user, quote the ruling and say what changed. Never quietly overrule it or quietly follow it.

## Working with other question skills

The calling skill or tool keeps its delivery format and adds these layers to each question.

- **Multiple-choice question dialogs** often show only the question and options. Put layers 1 and 2 in the question text when they fit; otherwise ask in a message with the full card. Write each option as a self-explanatory answer, the recommended one first, marked "(recommended)".
- **Questionnaires**, such as `designing-questionnaires`: layers 1 and 2 inline, layer 3 in each question's expandable detail.
- **`tracking-projects`** and **`orchestrating-work`** read this same ledger and keep no list of their own. A block for a run's task is written `<rootSlug>/<task>`.
- **Grilling interviews:** one question at a time, each with its layer 1 and a two-line layer 2.
- When the decider is not technical, fit the wording to them with `explain-to`.

## Done when

Someone who saw only this message could answer every card in it and say why each exists; every other open decision is covered by the summary line, never a label; every fact traces to a source or carries a confidence label; and the ledger holds every card shown and every ruling.

## Example

**D1. Backfill the 41,200 existing orders before Friday's release, or ship with new orders only?**
**Recommendation:** (b) ship Friday with new orders only and backfill early next week. The release stays on date; reports lack the tax region for older orders for about a week.

- **Why it's asked:** Finance asked for a tax region on every order, and the backfill cannot finish before Friday's cutoff. Your release-date rule and Finance's request now conflict.
- **Now:** the tax-region column is live in staging; only new orders fill it.
- **Example:** order 88231, placed 2 November in Ohio. With (b), Monday's regional report leaves it out of Ohio's total until the backfill runs. With (a), it counts under Ohio on day one.
- **Options:**
  - (a) Backfill first. Takes about 6 hours and moves the release to Monday.
  - (b) Ship now and backfill next week. Regional reports are incomplete for about a week.
  - (c) Never backfill. Breaks Q4 tax filing for older orders.
- **Tradeoff:** one week of incomplete regional reports. Finance's filing deadline is 15 January, so the delay is safe (inferred from their stated deadline).
- **Holding up:** `cut-release-branch`, cutting the release branch on Thursday.

- **Evidence:**
  - The backfill dry run on a staging copy took 5 h 48 m ([backfill subthread](https://example.com/threads/backfill-dry-run)).
  - Your ruling on 28 November: "The release date doesn't move for anything short of data loss." ([message](https://example.com/threads/release-plan#ruling)).

Until the user answers, later replies give only this line about D1:

Decisions: 1 open, 1 blocking (D1 blocks cut-release-branch); 0 decided without you, 0 not yet shown. Details: https://example.com/decisions
