# Track owner decisions in a ledger and report them by count

## Problem

An agent that waits on its owner repeats every open decision in every reply. `decision-needed` requires it: "A reminder is an ask. Repeat the full card". In the orchestrated run of 2026-12-14 the lead also re-listed "Decisions I made that you can veto" in most of its replies. The owner asked for this instead (2026-12-14): "it should simply state there are x open decisions, with x blocking and mention file/artifact where they exist", handled in `decision-needed`, with `orchestrating-work` leaning on it.

Nothing on disk says which decisions are open, what each one blocks, or how the owner ruled. After a compaction the agent depends on its summary for them, and the run recorder's report lists "what the owner still has to decide" under what it cannot know.

## Design

`decision-needed` owns a ledger: one JSON file per repository, kept by `scripts/decisions.py` (Python standard library only) and described by `assets/decisions.schema.json`. The card is still written as the skill says. What changes is that it is shown once and then counted.

**The file.** `.nthplusio-skills/decisions.json` at the repository root, for every skill: `decision-needed`, the run recorder of `orchestrating-work` and `tracking-projects` read and write this one file and keep no list of their own. It is tracked in Git and committed with the work it belongs to. Its backup, its scratch file and `decisions.md`, which `render` writes beside it for people, are ignored. Because two branches can each add the same id, every load refuses a ledger with a repeated id or a `nextId` that is not above every id, and `decision-needed/references/ledger.md` says how to repair the file after a merge.

**An entry** has:

- `id`: `D1`, `D2`, given by the script and never reused.
- `kind`: `ask` (the owner must answer) or `decided` (the agent decided, and the owner may veto).
- `question`, `recommendation`, `options`, and `card`, the full card as Markdown.
- `blocks`: what waits on the answer, as a list. Empty means nothing waits. A task of an orchestrated run is written `<rootSlug>/<task>`.
- `status`: an ask is `open`, `answered` or `withdrawn`; a decided entry is `standing` or `vetoed`.
- `ruling`: the owner's own words, when, and where they said it.
- `shown`: when and where the full card was last put in front of the owner, or null.

**Commands.** `add`, `shown`, `answer`, `veto`, `withdraw`, `edit`, `publish` (records the URL of an artifact or page that holds the rendered ledger), `render`, `list`, `check`, and `summary`. `summary` prints the one line the agent puts in a reply:

`Decisions: 3 open, 1 blocking (D2 blocks final-check); 4 decided without you, 1 not yet shown. Details: <URL or path>`

With nothing open it keeps the count of choices that stand, as in `Decisions: none open; 1 decided without you, 0 not yet shown. Details: <URL or path>`, and prints `Decisions: none open.` alone only when nothing stands either. An `edit` that changes the question, options, recommendation or card clears `shown`, so a changed decision is shown again, and `answer` refuses an ask whose current card is not recorded as shown. `add` and `withdraw` take `--at`, so a decision moved in from an older record keeps its date.

**The rule in `decision-needed`.** Show a card in full when the ledger says it is not yet shown, when the owner asks to see the decisions, and in a new thread, where `list --not-shown-in <thread>` returns the cards shown only elsewhere. In every other reply give the `summary` line and nothing else about them. Record the owner's answer with `answer` or `veto`, in their words. Where the agent has no files (the chat-only bundle), the message that holds the card is its home: give the counts and point at that message.

**What `orchestrating-work` does with it.** The recorder reads the repository's ledger when it exists, through its own byte-identical copy of `decisions.py`:

- `next` prints the repository's counts, the summary line and where the details are, and lists each task of this run that an open ask holds under `awaitingDecision`. An ask holds a task when its `blocks` names `<rootSlug>/<task>`; a block that names another run's task holds nothing here. A held task is not launchable, and `reserve` and `dispatch` refuse it, naming the decision.
- The token on writes covers the ledger, so a new or answered decision, by this run or by another skill, makes the lead read `next` again.
- `report` gains a Decisions section that marks the asks holding this run's tasks, and drops the two lines about decisions from "What the recorder cannot know" when a ledger exists.
- The standing rules tell the lead to record each decision in the ledger and to give the summary line in replies.
- A ledger the recorder cannot read is never taken as "no decisions": no task starts until it is repaired, and every other command still works. A `decisions.json` left in a run's workspace by an earlier version is not read, and `next` says to move its entries.

A run in a repository without the file behaves as before, with the same token.

**What `tracking-projects` does with it.** The project record holds no decisions. `record.py check`, `parse` and `overview` read the ledger through the skill's own copy of `decisions.py`, and the overview page draws its tiles, its blocking-first queue, the choices open to veto, the rulings in the owner's words and the stopped items from it. `check` fails on a record that still has decisions written in it and prints the `decisions.py` commands that move each one, with its own date. The record's Decisions section may hold only the paragraph that names the ledger. Elsewhere `check` fails on a list item, numbered item, table row, quote, heading or HTML line that asks a question, opens with a decision's id or label, holds a verb of ruling or saying without citing an id the ledger holds, or is a heading that names an owner or a ruling, and on any cited id the ledger lacks; the skill's `references/document.md` gives the words. Ordinary lines such as `- Owner: Dana` and `- Pending CI` fail too, which the owner accepted in D19. A decision told in plain prose, or with none of the marked words, is beyond a reliable check, so the skill's text forbids it instead. A card names what it holds up in backticks, and `check` fails unless those names are exactly the ask's `blocks`. `record.py` refuses a `--ledger` inside a Git repository that is not that repository's own ledger.

**Showing and merging.** `shown` needs `--where` and takes `--at`. `list --not-shown-in <thread>` leaves out a card last shown at the ledger's current published address. A ledger with a repeated id, a `nextId` that is too low or Git's conflict markers is refused with the repair for a merged ledger, which keeps both sides' entries; only other faults point at the backup.

## Acceptance criteria

- [ ] `decisions.py summary` prints the line above from the file alone, with the right counts for open, blocking, decided and not yet shown, and names the published URL when one is recorded and the file path when not.
- [ ] An ask can be answered once; `answer` on an answered or withdrawn ask is refused, and so is `veto` on an ask. A ruling keeps the owner's words unchanged.
- [ ] An `edit` to the question, options, recommendation or card clears `shown`; an edit to `blocks` does not.
- [ ] A ledger that does not fit the schema is refused with the path of the fault, without a traceback.
- [ ] `decision-needed` tells the agent to show a card once and to give the summary line afterwards, in both modes, and no longer tells it to repeat a card as a reminder.
- [ ] In a run, a task named in an open ask's `blocks` is held by `next` and refused by `reserve` and `dispatch`; answering the ask frees it.
- [ ] A write with a token from before a ledger change is refused.
- [ ] `report` shows the decisions when a ledger exists, and a run without one reports as before.
- [ ] `summary` keeps the count of choices made without the owner when nothing is open, and prints `Decisions: none open.` alone only when the ledger has nothing open, nothing standing and nothing to show.
- [ ] A repository has one ledger, `.nthplusio-skills/decisions.json`: `decision-needed`, the run recorder and `tracking-projects` all read and write that file through `decisions.py`, and no skill's text names another home for owner decisions.
- [ ] In a run, an open ask holds a task when its `blocks` names `<rootSlug>/<task>`; a block that names another run's task holds nothing in this run.
- [ ] This repository tracks `.nthplusio-skills/decisions.json` in Git and ignores only its backup and scratch files and the rendered page; a ledger with a repeated id, as a merge of two branches can produce, is refused with the id named.
- [ ] A `tracking-projects` record cannot disagree with the ledger about a decision. `record.py check` fails on a card whose Holding up names differ from the ask's `blocks`, and on a decision id cited anywhere in the record, outside code, web addresses and Markdown link targets, that the ledger does not hold. Outside the Decisions section and the old decision sections, which keep their own rules, it fails on a list item, numbered item, table row, quote, heading or HTML line, outside code, that (a) holds a question mark, `?` or `？`, outside a code span, a web address or a Markdown link's target; (b) opens, in the line or in a table cell, with a decision id in any wrapping, such as `D12 -` or `(D12)`, or with a decision's label: Decision, Decided, Question, Open questions, Ask, Recommend, Ruling, Ruled, Waiting on, Pending, Owner, Approved, Veto, Options, Holding up, Needs and their forms; (c) holds a verb of ruling or saying (chose, chosen, decided, ruled, approved, agreed, accepted, vetoed, signed off, said, says), unless the line cites an id the ledger holds or is a Done row of Kind Delivery; or (d) is a heading that names an owner, a ruling, a question, a decision, an ask, a veto or an approval. Three lines of the record's format are exempt: its own section headings; its title in the form `# <Project>: work done and remaining`, from (b) and (d) only; and the Lanes table's header row when its cells are exactly Lane, Owner, Branch, State, Now. Two lines fail with their earlier messages instead: the Where things stand bullet that opens `- **Waiting on`, and a Done row of Kind Ruling. Every form the third final check listed as passing now fails, and its two false positives, a `~~~` fence and `x?.y` in a code span, now pass. Stated limits: plain prose, apart from a cited id; a ruling told with none of these words, such as `- Friday it is`; the wording of a line that cites a held id, which is not compared with the ledger; a Delivery row that states a ruling; and a token such as `D2` that is not a decision id, which fails. Its overview page shows the owner's queue, the choices open to veto and the rulings from the ledger.
- [ ] After a merge that leaves a repeated id, no refusal or `doNow` step tells the agent to restore `decisions.json.bak`; a card recorded as shown always says where, and a card shown on the published page is not returned as unshown in a new thread.
- [ ] Each rule above has a test that fails when the rule is removed. For `record.py check` this is shown by the 103 removals the final checks made, each caught by a test; a rule nobody removed is not proven (the owner's ruling on D28).
- [ ] `npm run verify` exits 0.

## How to verify

- `python3 -B -m unittest discover -s skills/scoussens-skills/decision-needed/evals`
- `python3 -B -m unittest discover -s skills/scoussens-skills/orchestrating-work/evals`
- `python3 -B -m unittest discover -s skills/scoussens-skills/tracking-projects/evals`, and with `TRACKING_BROWSER_TEST=1` for the two browser tests of the overview page
- A scratch run under `/tmp` in a scratch Git repository: add an ask that blocks one task as `<rootSlug>/<task>`, see `next` hold it and `dispatch` refuse it, answer it, see the task offered.
- `npm run verify`

## Decisions

The decisions of this change are entries D1 to D30 in the repository's ledger, [`.nthplusio-skills/decisions.json`](../../.nthplusio-skills/decisions.json), which this change introduces. D1 to D4, D19, D23, D24, D28 and D30 are the owner's rulings, in their words; D5 to D18, D20 to D22, D25 to D27 and D29 were decided by the lead or a worker and stand unless the owner vetoes them. List them with `python3 -B skills/scoussens-skills/decision-needed/scripts/decisions.py list`, or write a readable page with `render`.
