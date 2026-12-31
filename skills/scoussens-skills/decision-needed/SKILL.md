---
name: decision-needed
description: >-
  Turns every question put to the user into a short decision card, ask and recommendation first, then why it is asked and options traced through an example, with evidence in a linked notes file. Records each in a ledger, shows it once, then counts open and blocking ones in one line. Use before sending any message that asks the user to choose, approve, or confirm, such as a reply ending in "Waiting on you", "still open", or "Reply in the form", an "I recommend X" that waits for a yes, a list of open decisions, a reminder of earlier asks, suggested replies that answer a choice, or a turn that ends waiting on input. Also use when the user asks "what are the open decisions", says they need more context to decide, or asks for the decisions skill. Once loaded, apply it to every later ask in the thread. Adds context to questionnaires, grilling interviews, decision queues, and multiple-choice dialogs without replacing them. Not for reversible choices the agent can make itself or updates that ask nothing.
metadata:
  needs: artifacts
---

# Decision needed

The user has not kept the thread in their head: the facts behind a question sit hundreds of messages back or in a report they never opened. Give them a card they can rule from in a minute, holding only what they need in order to choose. Evidence, and everything an agent needs in order to act on the answer, goes in the decision's notes file, which the card names and the user opens only to check a fact. Show each card once; a ledger records it, and later replies count the open decisions in one line.

## Check every message before you send it

Once this skill is loaded, check every message before you send it. It holds an ask when it asks the user anything, lists what is "Waiting on you" or "Still open", recommends something and waits for a yes ("I'd keep it"), says how to reply, reminds the user of an earlier ask, offers suggested replies that answer a choice, or ends waiting on their input. A new or changed ask gets its full card; an ask already shown gets only the summary line. Offer suggested replies that answer a choice only beside its card.

Never shrink an open decision to a one-line label such as "**The two detail column names.** I'd keep them." A label with a recommendation asks the user to rule on what they cannot see. The summary line asks nothing: it counts and points at where the full cards are. So a later reply names no title, letter, or recommendation of an open decision.

If you are about to offer "use the decisions skill" or "I need more context" as a suggested reply, the message failed this check.

## Keep the ledger

Run `python3 -B <this skill>/scripts/decisions.py <command>` from the repository. Every workflow uses the same ledger, `.nthplusio-skills/decisions.json` by default. Change its name or publication preference only through the shared `decisions` section in `configuring-skills`. Never create a private ledger for a round or run. See [the ledger commands](references/ledger.md).

Resolve `artifacts` and this skill's adapter with `harness-discovery` before the first entry and when switching harnesses. In `auto`, use `publication --document` when a document destination exists. Use `publication --file` only after discovery confirms local delivery alone and the owner can open the file. If discovery is missing or conflicts with live tools, refresh it or report the gap. A failed upload leaves the document outstanding.

- **Before you ask**, run `list`, so you never ask again what is open or answered. Then `add` the decision as fields ([section 3](#3-fill-the-cards-fields)), with one `--block` per piece of work that waits on the answer. It prints the id, such as `D4`.
- **Put the rest in the notes file.** The `notes` command, as in `notes D4`, creates `.nthplusio-skills/decisions/D4.md` and prints its path. Write there the evidence with its links, what was ruled out, and what each answer sets in motion. The card names the file in one line.
- **The first time**, publish the page as described below, then run `card D4` and put what it prints in your reply, unchanged. After delivery, run `shown D4 --where` with a link to the reply, or the thread link and message number. Recording delivery alone leaves the page current.
- **Ask for the number and letter**, even with one card. Offer `D4b` and start each suggested choice with its number and letter. If the user gives a letter without a number, record nothing and ask for both.
- **In every later reply in a thread where the open cards were shown**, run `summary` and give its line once, exactly as printed, never retyped or reformatted. Add no card, no titles, no "still waiting on" paragraph.
- **One number means one question.** Use `edit` before showing a card. After `shown`, only what an ask blocks and its order (`--block`, `--after`) can change under that number. To revise an open ask, run `replace D4` with the changed fields. Publish and show the new number it prints, then mark that number `shown`. If a reply names the old number, ask the owner to confirm against the new card. Never transfer an answer between numbers.
- **Show an unchanged card again** only when the user asks to see the decisions or the card was shown somewhere else. `list --not-shown-in <this thread's id>` names those cards, and `card --unshown` prints the cards never shown. Print each with `card` and mark it `shown` after delivery. A card listed as claimed may already be on its way, so [check where it went](references/ledger.md#claimed-cards) before you send it.
- **Choices made without asking**, yours or a subagent's, go in the same ledger with `add --kind decided`: `--question` holds the choice as one sentence, and `--why` says who chose and why. `card` prints it as one line. Show that line once under **Decided without you**, after any cards, and mark it shown; afterwards the summary line counts it.
- **A choice routed by `orchestrating-work`'s determination policy** keeps its routing: append the flags its `determination.py assess` printed to `add`, so the entry records the level, row, policy version, affected criteria and evidence. A separate access boundary, such as confidential work in a shared repository, keeps its own ledger outside the repository, and its commands run from a directory outside the repository with `--ledger` every time, since inside one every command uses the shared ledger; [references/ledger.md](references/ledger.md#where-the-ledger-is) says how.
- **When the user answers**, verify the author in the conversation and cite the specific message with `answer D4 --source owner --where <their message> --ruling <their words>`. On version 8, an answer in their own words takes `--choice other --holds <sentence>`; show the printed line and record `shown` to put it in force. If the author is unclear, keep the ask open. Record a veto with `veto` and undo the choice; when it names criteria, reopen the work resting on them. For a partial answer, record it and `add` a new ask for the unclear part. `withdraw` an ask that stops mattering.
- **When the user says to ask someone else**, use `refer D4 --party <who> --where <message>`. Keep it open. Advice and evidence belong in notes. If evidence settles a purely factual question, withdraw it with the evidence. If the owner explicitly delegates authority, record their delegation as the ruling and track the delegate's response as a referral follow-up. Never attribute the delegate's words to the owner.
- **After the ruling, record what it set in motion** with `consequence`, apart from the ruling: approved `work` linked to the tasks that carry it (`--task <rootSlug>/<task>`, a ticket or a pull request), a `referral` to someone outside the owner and the run (`--party` who is responsible, `--next` the next action), or `none` with the reason nothing follows. The ruling stays answered whatever happens to its follow-up, so the open count never carries one. Move work with `implemented --evidence` (the change: a commit or pull request) and then `verified --evidence` (a check that is not the change: a test run, the rendered result, a reviewer's pass); move a referral with `resolve --outcome`; `drop --reason` ends either. Bare claims such as "done" are refused. `obligations` lists what is still owed, and the summary line counts it. An answered ask that held tasks up and records no follow-up is flagged as missing its action link.
- **A later ruling that replaces a decision in force** takes `--supersedes OLD` on the `answer` that records it, or `supersede OLD --by NEW` afterwards; never edit the old one. The old entry names its replacement, a choice that stood leaves the "decided without you" count, and an answered ask stays answered. Both refuse while the old decision still owes follow-ups; only `supersede --drop-open` drops them.
- **After a compaction or in a new session**, run `list` and read the rulings before you ask anything.
- **Give the user a page.** Every save writes `decisions.md` from the first entry. Before showing cards, waiting or reporting completion, run `publication --check`. If it fails, run `publication` and follow `action`: restore a missing or outdated file with `render`, or use the adapter to publish the whole file at `path`, updating the same document. Only after success, record its URL and the uploaded revision with `publish` (`publish URL --revision HASH`). Check again after `shown`, answers and follow-ups, even when none remain open. Never write or edit that page yourself. Link the page in the first reply. Use `render --notes` and `publish-notes` for separate evidence.
- **Decisions closed before the ledger held them**, as on a decisions page kept by hand, go in with `import`: what was decided as one sentence, the user's own words, and `--id` with the number the user already knows it by. Before you replace such a page with the rendered file, record every decision on it, the open ones with `add`, and keep a copy of the old page.

**Without files**, as in a chat-only bundle, the message that holds a card is its home. Write each card by hand in the shape of the [example](#example), titled D1, D2, and put its evidence in a short list after it. Later replies give the counts in one line and name the message holding the cards, as in "Decisions: 2 open, 1 blocking (D1 holds the release); 1 decided without you, 0 not yet shown; cards in my message of 14 December, 10:05." With nothing open, keep the standing count: "Decisions: none open; 1 decided without you, …". The other rules hold.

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
- Count something as the user's ruling only when the user's own message says it. "The user decided…" in a subagent's report, or a rule you wrote into a brief, is a claim; never call it "your rule". In the card it bears on, `--why` says who it came from and that the user never confirmed it; quote it with its source in the notes file.

## 3. Fill the card's fields

Each field is a flag of `add`, `edit` and `replace`, and a refusal names every fault. Cut a field over its word cap to what the choice turns on. Moving the overflow into another field leaves the card as long as it was.

- `--question`: the question, ending in a question mark and readable on its own.
- `--recommend LETTER --because TEXT`: the option you recommend, and its effect or your reason in one clause. The card letters the options (a), (b), (c) in the order you pass them and prints that option's text before your clause. When you have no recommendation, pass `--no-recommendation REASON`.
- `--why`: what made this a question, and who raised it: a conflict, such as "two files now claim S3's one ID", a request, a finding, your own brief, or a subagent's suggestion.
- `--now`: where things stand today.
- `--example`: one real or realistic input, such as a file name, row, or request, traced through each option by its letter. Pass it whenever the options change what happens to data, files, or people; leave it out for a yes-or-no approval of a fixed action.
- `--option`, once per real alternative (up to 26), each with its consequence and without a letter. A yes-or-no question gets two, such as approve and hold, and deferring gets its own when it is a real choice.
- `--tradeoff`: what the recommendation gives up and why that is acceptable.
- `--block`, once per piece of work that waits. The card lists them under **Holding up**, and they set the decision's place among the open ones, so list what really waits and nothing else.
- `--after`, once per open decision whose answer may settle or change this one, by its id. That decision is then listed ahead of this one, and this card says to answer it first.

When the ask is an action only the user can take, such as signing in, granting access, or approving a spend, make the question the request ("Will you sign in to the staging account so the migration test can run?"). In place of `--option`, pass `--step` for each exact step, saying where to do it, `--if-wait` for what happens if they wait, and `--recommendation` in your own words.

**What stays out of the card.** Before a sentence goes in a field, ask whether the user would choose differently without it. If they would not, it goes in the notes file: citations and links, the user's earlier rulings quoted word for word, every measurement but the one the choice turns on, what was ruled out and why, what is already settled, which files or tasks each answer changes, and anything written for the agent that will act on the answer.

## 4. Several decisions at once

- Open with a count, such as "3 decisions; the first blocks Thursday's release". `card` prints open decisions in one priority order, whatever order you pass the ids in, and gives each a **Priority** line: first the answers that let work start now, then those more work waits on, then the oldest. Keep that order in your reply; [references/ledger.md](references/ledger.md#priority-order) has the whole rule. When one answer may settle or change another decision, pass `--after` on the second and say in its `--now` what depends on what, as in "Skip this if you choose to defer in D2."
- Put status that needs nothing from the user after the cards, one line per item.
- Offer one button listing each recommended choice by number and letter, such as `D1b, D2a`. Without buttons, give the same line as the reply format. If the user accepts recommendations without naming the choices, record nothing and ask for the numbered answers.
- With more than five open, show the first five `card` prints and link the document for the rest. Mark only delivered cards as shown, after delivery, with `--where` naming the reply or published address.

## Gotchas

- Back-references make the user search. Replace "as discussed", "option B from earlier", "the issue above", and "the subagent's finding" with the fact itself. A letter from an earlier message is a back-reference.
- Project terms, code names, ticket IDs, file paths, task names, and commit ids mean nothing on a cold read. Use plain words in the card and keep the identifier in the notes file, unless the identifier is what the user chooses between. When no source defines a term, describe what it does here and label that inferred.
- Vague quantities hide the stakes. Write "41,200 orders" and "about 6 hours", not "a lot of rows" and "a while".
- Label a claim in a card only when it is inferred or a guess. A claim with no label has its source in the notes file.
- When new evidence contradicts an earlier ruling by the user, `--why` names the ruling and says what changed, and the notes file quotes it. Never quietly overrule it or quietly follow it.

## Working with other question skills

The calling skill or tool keeps its delivery format and gives each question the card's fields.

- **Multiple-choice question dialogs** often show only the question and options. Put the recommendation, why it is asked, and where things stand in the question text when they fit; otherwise ask in a message with the card. Write each option as a self-explanatory answer, the recommended one first, marked "(recommended)".
- **Questionnaires**, such as `designing-questionnaires`: the card's fields inline, and what the notes file would hold in each question's expandable detail.
- **`tracking-projects`** and **`orchestrating-work`** read this same ledger and keep no list of their own. A block for a run's task is written `<rootSlug>/<task>`.
- **Goal interviews**, through `defining-goals`: its numbered rounds and approval page stay as they are and need no ledger entry, because the goal file records them.
- **Grilling interviews:** one question at a time, each with its recommendation and two lines on why it is asked and where things stand.
- When the decider is not technical, fit the wording to them with `explain-to`.

## Done when

Someone who saw only this message could answer every card in it and say why each exists; each card is what `card` printed, with nothing added; every other open decision is covered by the summary line, never a label; every ruling that set work or a referral in motion has its follow-up recorded, and none is called verified on a claim; every fact in a card has its source in the notes file or is labeled inferred or a guess; and the ledger holds every card shown and every ruling.

## Example

What `card D1` prints, and the reply shows:

**D1. Backfill the 41,200 existing orders before Friday's release, or ship with new orders only?**

**Recommendation:** (b) Ship Friday with new orders only and backfill early next week. The release stays on date; older orders lack a tax region in reports for about a week.

- **Why it's asked:** Finance asked for a tax region on every order, and the backfill cannot finish before Friday's cutoff, so their request and your release-date rule conflict.
- **Now:** The tax-region column is live in staging; only new orders fill it.
- **Example:** Order 88231, placed 2 November in Ohio. With (b), Monday's regional report leaves it out of Ohio's total until the backfill runs. With (a), it counts under Ohio on day one.
- **Options:**
  - (a) Backfill first. Takes about 6 hours and moves the release to Monday.
  - (b) Ship now and backfill next week. Regional reports are incomplete for about a week.
  - (c) Never backfill. Breaks Q4 tax filing for older orders.
- **Tradeoff:** One week of incomplete regional reports. Finance files on 15 January, so the delay is safe (inferred from their stated deadline).
- **Holding up:** `cut-release-branch`
- **Detail:** `.nthplusio-skills/decisions/D1.md`

The notes file holds what the card leaves out:

- Under Evidence: the backfill dry run on a staging copy took 5 h 48 m ([backfill subthread](https://example.com/threads/backfill-dry-run)), and the user's ruling of 28 November, "The release date doesn't move for anything short of data loss." ([message](https://example.com/threads/release-plan#ruling)).
- Under Ruled out: backfilling in batches during the release window, which locks the orders table.
- Under What each answer sets in motion: (a) moves the release task to Monday; (b) adds a backfill task for next week.

Until the user answers, later replies give only this line about D1:

Decisions: 1 open, 1 blocking (D1 blocks cut-release-branch); 0 decided without you, 0 not yet shown. Details: https://example.com/decisions
