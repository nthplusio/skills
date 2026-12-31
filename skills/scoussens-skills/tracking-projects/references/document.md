# The record, section by section

The record is one Markdown page. Start it from
[`../assets/tracking-document.template.md`](../assets/tracking-document.template.md);
[`../assets/example-record.md`](../assets/example-record.md) is a filled-in
example. `scripts/record.py` finds sections by these heading words, so keep
them: a heading may add words after them, such as `### Lane work (3 active)`.
The record holds no owner decisions; they are entries in the decisions ledger
(see [Decisions](#decisions)).

## Header

- **Title:** `# <Project>: work done and remaining`.
- **Editing rule:** one sentence naming the editor, saying workers read the
  mirror and report changes by message instead of editing.
- **Mirror command:** the exact command a worker runs to read the mirror.
- **`Last updated: YYYY-MM-DD`:** change it on every edit. Host-specific date formatting belongs in its integration reference.
- **Overview embed:** the overview visual, when the host can show one (see
  SKILL.md, step 5).

## Where things stand

Three to five bullets the owner can read in ten seconds: the result so far,
the delivery head with its CI result, and where the mirror lives. Leave out
how many decisions wait on the owner: the overview puts the ledger's summary
line above these bullets, and `record.py check` fails on a "Waiting on" bullet. Rewrite these
bullets at each milestone; do not append to them.

Include a **Feedback** bullet naming the manual or automatic review mode, a usable destination, the editor and what starts review. On a static host, this is the route to use instead of embedded form controls. Keep it current when the route changes.

## Lanes

A table: `Lane | Worker | Branch | State | Now`. One row per worker thread,
person or watcher. State is a plain word: Working, Held, Idle, Watching or
Ended. **Never put a dropdown chip or other interactive chip in a table**: chip
syntax contains `|` and breaks the row, and repeated saves stack escape
characters.

## How open questions get answered

The owner's rule for answering questions, with its date: the sources in their
fixed priority order, that a research thread checks each question first, that
only unsettled questions reach the owner, and what the editor decides itself.
[`answering-questions.md`](answering-questions.md) describes the procedure.

## Remaining work

### Decisions

One short paragraph naming the ledger and saying the overview shows it, and
nothing else: `record.py check` fails on any other line here, prose included.
It also fails on the old decision headings at any level. Everywhere outside
code (backtick and `~~~` fences, code spans), a web address and a Markdown
link's target, it fails on a decision id the ledger does not hold. In any other section it fails on a list item, numbered
item, table row, quote, heading or HTML line that:

- holds `?` or `？` outside a code span, a web address or a Markdown link's
  target;
- opens, in the line or in any cell of a table row, with a decision id in any
  wrapping, such as `D12 -`, `(D12)` or
  `**D12**`, or with a decision's label: Decision, Decided, Question, Open
  questions, Ask, Recommend, Ruling, Ruled, Waiting on, Pending, Owner,
  Approved, Veto, Options, Holding up, Needs, Answered by research or Open to
  veto;
- holds a verb of ruling or saying: chose, chosen, decided, ruled, approved,
  agreed, accepted, vetoed, signed off, said or says, unless the line cites an
  id the ledger holds, which makes it a reference, or is a Done row of Kind
  Delivery;
- is a heading that names
  an owner, a ruling, a question, a decision, an ask, a veto or an approval.

Three lines of the format are read differently. The record's own section
headings are not read as decisions. Its title, in the form
`# <Project>: work done and remaining`, is exempt from the label and heading
rules only, so a project may be named `decision-ledger`, while a title with `?`
or a verb of ruling still fails. The header row of the table under Lanes is not
read, only when its cells are exactly Lane, Owner, Branch, State, Now. Refer to a decision
by its id instead, as in "held on D4". The check has limits, which are yours to
keep: it does not read plain prose outside the Decisions section, so never
tell a decision there; it misses a ruling told with none of these words, such
as "- Friday it is"; it does not compare the wording of a line that cites an
id with that decision in the ledger; and it does not read a Done row of Kind
Delivery for a ruling. It also fails on any `D<n>` token outside code that is
not a decision id, such as a part number D2: write that one in a code span.

The ledger defaults to `.nthplusio-skills/decisions.json`: one per
repository, the same file `decision-needed` and a run's recorder use. `--ledger`
has two uses only: naming that file when a command runs from outside the
repository, and naming the ledger of a project in no Git repository.
`record.py` refuses a ledger inside a repository that is not its own file. Write it only with
`python3 -B <this skill>/scripts/decisions.py`, a copy of `decision-needed`'s
script; [`decisions.md`](decisions.md) gives the commands an editor uses.
Each place a decision sat in a record written before the ledger maps to one
state:

| Where it sat | In the ledger | Command |
| --- | --- | --- |
| Needs the owner, open | an ask, status `open` | `add` with the field flags and `[--block NAME]...` |
| Holding up | the ask's `blocks`, one name each | `add --block NAME`, or `edit ID --block NAME` / `--no-blocks` |
| Decided by the editor (`decided by me`) | a decided entry, status `standing`, open to veto | `add --kind decided --question <the choice> --why <who chose and why> --at <its date>` |
| Answered by research, open to veto | a decided entry, status `standing` | `add --kind decided --question <the answer> --why <what settled it> --at <its date>`, then `notes ID` for its sources |
| Owner ruled (an item checked off with its ruling) | an ask, status `answered`, the owner's words in `ruling` | `import --question <what was decided> --ruling-file <words> --at <time> --where <message>` |
| Decisions already approved | an ask, status `answered` | `import --question <what was decided>` with the approval's words and date |
| Vetoed (an answer the owner overturned) | a decided entry, status `vetoed` | `import --kind decided --question <the choice> --ruling-file <words> --at <time>`; `add` a new ask when the question is still open |
| Stopped | an ask, status `withdrawn`, with the reason | `import --question <what was asked> --withdrawn <why, and what replaced it> --at <its date>` |
| Ruling row in Done | the `ruling` of the entry it settled | `answer <id> --source owner --where <message> --ruling-file <words>` or `veto` on that entry, or `import` when the ledger lacks the decision |

`import` records a decision that is already closed as one row: what was
decided and how it closed. It takes none of a card's fields, since nobody rules
on it again, and `--id D19` keeps a number the owner already knows it by.

An older item that is still open maps its fields to the flags of `add`: Context to `--why` and
`--now`, each of its Options to one `--option`, Recommendation to
`--recommend` and `--because`, Why to `--tradeoff`, and Holding up to `--block`. Its
Sources checked go in the entry's notes file: run `notes ID` and write them in
the file it prints.

A `--block` name is a plain name, such as `lane 2 write-back`, except for a task
of an orchestrated run: name it `<rootSlug>/<task>`, the form the run's recorder
reads to hold that task. Use plain names for everything else.

Pass `--at` to `add` and `import` with the date the record gives each moved
item, so the overview dates it then and not on the day of the move;
`record.py check` prints both.

The ledger keeps what the overview needs: the fields of each card, what it
blocks, its status, the owner's words with when and where, and when the card
was shown. It has no field for which of "research" or "decided by me" settled
a standing choice, so its `--why` opens with it, as in
`--why "Decided by me: a Spine shows one Book at a time for now."`.

#### The card

`decisions.py` builds an ask's card from the fields passed to `add`, and
`decisions.py card ID` prints it. Show the owner that text; never write a card
yourself. `add`, `edit` and `replace` refuse an ask that lacks a required field, and any
field over its word cap; `add --help` gives each cap.

| Card label | Flag | Holds | Required |
| --- | --- | --- | --- |
| Title | `--question` | The question in plain words, ending with `?`. The card puts the id before it | yes |
| Recommendation | `--recommend`, `--because` | The letter of one option, then why. When research could not form one, `--no-recommendation` with why not; with steps, `--recommendation` | yes |
| Why it's asked | `--why` | What made this a question and who raised it | yes |
| Now | `--now` | Where things stand today | yes |
| Example | `--example` | One real input traced through each option by its letter | no |
| Options | `--option`, one each | The real alternatives, each with its consequence, written without letters. The card letters them (a), (b) | two or more, unless the ask has steps |
| What you do, If you wait | `--step`, one each, and `--if-wait` | For an action only the owner can take: the exact steps in order, and what happens if they wait | in place of options |
| Tradeoff | `--tradeoff` | What the recommendation gives up and why that is acceptable | no |
| Holding up | `--block`, one each | Each thing that waits on the ruling. The card prints "nothing yet" without one | no |

A standing choice takes two fields: `--question`, the choice as one sentence,
and `--why`, who chose and why, and why it is reversible or what research
settled it.

The fields hold only what the owner needs in order to choose. Everything else
goes in the entry's notes file, `.nthplusio-skills/decisions/<id>.md` beside
the default ledger, which `decisions.py notes ID` creates and prints: the
sources checked, each with a citation (`file:line`, meeting and timestamp or
cue, or the query and its counts), the sources that had nothing, the research
thread's link, what was ruled out, and what you need to act on each answer.
The card and the overview name that file in one line and never print it.

When feedback arrives, keep its identity, original words and receipt with the
ruling: `--where` names the source message, and `--ruling-file` keeps the
words unedited. A question the owner asks back leaves the ask open. If the
clarification changes the card, run `replace ID` with the changed fields and
show the owner the new number and card before recording an answer.

### Lane work

One checklist item per active piece: the lane, the piece, its state, and what
it waits on. Check an item off when it is delivered, and add a Done row for it.

## Done

A history table, newest first: `Date | Kind | What | Where`.

- **Date:** `YYYY-MM-DD`, or `earlier` for rows carried over from before the
  record existed.
- **Kind:** `Delivery` for work pushed or merged, `Other` for other recorded events, or `Unclassified` when the evidence does not establish the kind. Classify the event, not words in its description or the presence of a commit link. A docs delivery that implements a ruling is a delivery. Rulings are not rows here: the ledger holds them, and the overview's History adds them.
- **What:** what landed, in one sentence. Then the checks that were run, with
  their counts, and the CI result with a link to the run. Say "CI green on
  the first run", or say exactly what failed and whether a rerun passed.
- **Where:** the commit, linked to its page, or the lane or thread for an
  event without one.

Delivered counts and CI totals include only `Delivery` rows. The History tab shows every row with the ledger's rulings among them, newest first.

When updating an older three-column table, add Kind and classify each row from its recorded evidence without changing its content or order. Leave uncertain rows `Unclassified`. Missing or blank Kind renders as Unclassified, remains visible in History, and does not count as delivered work; the overview flags these entries for review.
