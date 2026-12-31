# The decisions ledger

`scripts/decisions.py` keeps the ledger. Run it as `python3 -B <this skill>/scripts/decisions.py <command>`. It needs Python 3.9 or later and nothing else.

- [Where the ledger is](#where-the-ledger-is)
- [After a merge](#after-a-merge)
- [Commands](#commands)
- [Follow-ups and supersession](#follow-ups-and-supersession)
- [Priority order](#priority-order)
- [Word caps](#word-caps)
- [A ledger from an earlier version](#a-ledger-from-an-earlier-version)
- [The summary line](#the-summary-line)
- [Refusals and what to do](#refusals-and-what-to-do)

## Where the ledger is

A repository has one ledger: `.nthplusio-skills/decisions.json` at the root of its Git repository, the file every command uses when you pass no `--ledger`. Every skill records owner decisions there. `tracking-projects` and `orchestrating-work` read this same file and keep no list of their own; a run's recorder holds a task when an open ask blocks `<rootSlug>/<task>`, with `rootSlug` from the run's `plan.json`. A run has no `decisions.json` of its own.

From another checkout or a linked worktree, pass `--ledger` with the run root's shared ledger. The target repository controls its path and publication policy. Without that flag you read the current checkout. For a run outside Git, use the explicit `.nthplusio-skills` ledger path the recorder prints, even from a checkout. For other standalone files, run outside Git with `--ledger PATH` in a dedicated directory. Outside any repository the explicit path selects local delivery unless a document is required or already published. To rename the ledger, move it and its matching notes directory together and set `ledger` to `decisions-<name>.json` under `.nthplusio-skills` through `configuring-skills`. Keep archives outside the `decisions-*.json` pattern. The first save creates the ledger and `decisions.md`. A save of a one-file ledger keeps the previous one as a `.bak` beside it.

Only repository settings control `decisions.ledger` and `decisions.publication`. In `auto` (default), run `publication --document` for a hosted destination. `publication --file` requires discovery to list only local or empty destinations across the repository's harnesses. Missing or unknown mappings require discovery. `document` requires an upload. `file` selects Markdown delivery without discovery. A document requirement or published URL persists across sessions and takes precedence over local delivery. Give the owner a link they can open.

One ledger serves every skill inside one access boundary. Confidentiality comes before sharing across the repository: decisions that not everyone with the repository may read get their own ledger, at a path outside the repository. Inside a repository every command refuses any ledger but the shared one, so run that ledger's commands from a directory outside the repository and pass `--ledger` every time; it is delivered as its local Markdown file. Restrict that file once, as with `chmod 600`. No file the script writes is more open than the ledger: each save keeps the ledger's permissions, and the backup, the notes files and the rendered pages never keep a permission the ledger lacks.

Each decision can have a notes file, `decisions/<id>.md` beside the ledger, so `.nthplusio-skills/decisions/D4.md` for the default ledger. The directory takes the ledger file's name without `.json`, so a ledger passed as `--ledger release.json` keeps its notes in `release/`. It holds what the card leaves out. The script creates it and the card names it; what goes in it is yours to write.

Commit the ledger with the work it belongs to: the repository tracks `decisions.json`, the records and the notes files in Git, and ignores `decisions.json.bak`, `decisions.json.tmp` and the two rendered pages, `decisions.md` and `decisions-notes.md`, which `render` writes from them.

## After a merge

Two branches can each add `D7`. Every command then refuses the ledger and names the repair. Do not restore `decisions.json.bak`: it is not tracked and loses both branches' new entries.

**Version 8**, one record per decision: the branches conflict on `decisions/D7.json`. Run the commands the refusal prints: they keep one decision as `D7` and save the other under the next free number, then `renumber` it. `renumber D9` gives the record `D9.json` the number of its file name, with its follow-ups and replacement link, and names the records that still cite the old number. Change the ones that meant the moved decision.

**Version 7**, one file: repair the file itself.

1. Delete any conflict-marker lines and keep the entries of both sides. Give each entry from the branch merged in that repeats an id the next free number above the highest id. Renumber its follow-ups (`D7.1` becomes `D9.1`) and that branch's `after`, `supersededBy.by` and `replaces` references.
2. Set `nextId` one above the highest id.

Either way, move a replacement chain in order, so each successor has a higher number, give each decision its own notes file, run `check` until it prints ok, then tell the owner which ids changed.

## Commands

A flag value that starts with `-` needs the `--flag=VALUE` form. Ids are `D1`, `D2` and so on, never reused. Each command exits 0 on success and 1 on a refusal.

- `new --template NAME` prints a JSON form with a hint in each field; a hint you leave in counts as not given.
  - `choice`: two or more options. `approval`: exactly two, approve and hold. `action`: steps only the owner can take. `direction`: what the owner said unprompted, recorded as answered; show them once the sentence you give as `holds`. `decided`: a choice you made without asking.
  - Each option has its `text` and `then`, what happens if the owner picks it. Put `recommended`, with `because` and `gives_up`, on at most one; with none, give `no_recommendation`. Never name an option by its letter: what one does to the example goes in its own `in_example`.
- `submit FILE [--edit ID | --replace ID] [--at TIME] [determination flags]` checks the form and prints the new id. One refusal names every fault, and nothing is saved. To change a card, print it with `new --from ID`, then submit it with `--edit`, or with `--replace` once shown. On version 8 `edit` and `replace` send you here for a card written on a form.
- `add --question TEXT [--kind ask|decided] [--recommend LETTER --because TEXT | --no-recommendation REASON | --recommendation TEXT] [--why TEXT] [--now TEXT] [--example TEXT] [--option TEXT]... [--step TEXT]... [--if-wait TEXT] [--tradeoff TEXT] [--block NAME]... [--after ID]... [--at TIME]` records a decision and prints its id, such as `D4`, and nothing else. `--kind` defaults to `ask`.
  - An ask needs a `--question` ending in a question mark, `--why`, `--now`, and either two to 26 `--option` or one or more `--step`, never both. Write each option without a letter; the card letters them (a) to (z) in the order passed.
  - With options, recommend one by `--recommend LETTER --because TEXT`, stored as its letter, its text and the reason, or pass `--no-recommendation REASON`. With steps, pass `--recommendation`, and `--if-wait` if waiting matters.
  - A `decided` entry, a choice you made without asking, takes `--question`, holding the choice as one sentence, and `--why`, and no other field and no `--block`.
  - Repeat `--block` for each piece of work that waits on the answer. Write a task of an orchestrated run as `<rootSlug>/<task>`, such as `decision-ledger/final-check`, since every run in the repository has a `final-check`.
  - Repeat `--after` for each open ask the owner should answer before this one, because its answer may settle or change this one. It names another open ask, and two asks cannot wait on each other.
  - `--level LEVEL --row ROW --policy-version N [--criterion ID]... [--evidence TEXT]...` record how `orchestrating-work`'s determination policy routed the choice; its `determination.py assess` prints exactly these flags, with `--kind`. The first three go together. The entry's `determination` holds them with the actor, `owner` for an ask and `lead` for a decided entry, and `--why` holds the rationale. `list --json` shows it. An entry added without them has a `determination` of null.
  - An entry that breaks these rules or a [word cap](#word-caps) is refused once, naming every fault.
- `import --question TEXT (--ruling TEXT | --ruling-file FILE | --withdrawn REASON) --at TIME [--kind ask|decided] [--id ID] [--where TEXT]` records a decision that was closed before the ledger held it, such as one on a page kept by hand, and prints its id. It takes none of a card's fields, since nobody rules on it again; the page shows it as one row under Rulings.
  - `--question` is what was decided, as one sentence of at most 30 words. `--ruling` holds the owner's own words, and the entry is `answered`, or `vetoed` with `--kind decided`. `--withdrawn` holds the reason an ask was dropped unanswered.
  - `--at` is required: when the owner ruled, with its offset.
  - `--id D19` keeps the number the owner already knows the decision by. It must not be in the ledger. Later ids continue above the highest one.
  - Put the old card and its evidence in the notes file `notes ID` prints, when you will need them again.
  - A decision still open, or a choice that still stands, is recorded with `add`.
- `card (ID... | --unshown)` prints the card of each entry, built from its fields, with the open asks in [priority order](#priority-order) whatever order the ids come in; put that text in the reply unchanged. With more than one ask open, each open ask's card has a **Priority** line, such as `2 of 3. Holds up 1 thing.`, and an **Answer first** line when its `--after` names an ask that is still open. `--unshown` prints every open ask and standing choice not yet shown. Asks come first, then choices made without asking, one line each under **Decided without you**. It leaves out claimed cards and names each in a `note:` line on standard error. A card whose entry has a notes file ends with a **Detail** line naming it.
- `notes ID` creates the entry's notes file with the headings Evidence, Ruled out, and What each answer sets in motion, and prints its path. A file that exists is left as it is. It does not change the ledger, so the card stays shown.
- `shown (ID... | --all) --where TEXT [--at TIME]` marks cards as put in front of the owner, now or at `--at`. `--where` is required and names the place: a link to the reply, the thread's link or id, or the published page's address. `--all` marks every open ask and standing choice not yet shown or claimed. It refuses a card that a run still open has claimed.
- `shown ID... --claim [--at TIME]` fixes the wording of cards you are about to send, so that nobody sends them twice. `orchestrating-work` runs it for you. See [Claimed cards](#claimed-cards).
- `refer ID --party TEXT --where TEXT` records where the owner asked for advice or evidence. The ask stays open and still blocks its work. A `consequence --kind referral` instead tracks work after a ruling.
- `answer ID --source owner --where TEXT (--ruling TEXT | --ruling-file FILE) [--choice LETTER] [--supersedes OLD]... [--supersedes-part OLD PART]... [--at TIME]` records the owner's words and the message that authorized them. `--supersedes` marks each earlier decision [superseded](#follow-ups-and-supersession) in the same save. On version 8 it also stores the option the words name and, as `holds`, its text; pass `--choice` when they pick one without its letter. `--supersedes-part D4 'the closing time'` links a ruling that replaces only that part of D4, which stays in force. After `refer`, cite a distinct owner message by permalink, `message 42` or `message-id:<id>`. Verify the author yourself. The CLI cannot prove who wrote the words. The command refuses an ask whose current card is not recorded as shown, or is only claimed. `--at` must carry an offset, such as `2026-12-14T09:30:00-06:00`; the default is now.
- `veto ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT]` records the owner's veto of a choice you made, in their words. When the choice recorded the criteria it affects, the command names them, as in `D3 vetoed; work resting on C1, C2 is invalid until checked again`: reopen every check that covers them. No other entry changes, and neither does the evidence it holds.
- `withdraw ID --reason TEXT [--at TIME]` closes an open ask that no longer matters.

`--at` on `add`, `replace`, `shown`, `answer`, `veto` and `withdraw` records when it happened, such as when you move an older record's decisions into the ledger. It must carry an offset, such as `2026-12-14T09:30:00-06:00` or `2026-12-14T15:30:00Z`, and defaults to now.
- `consequence ID --kind work|referral|none --what TEXT [--task NAME]... [--party TEXT] [--next TEXT] [--at TIME]` records what a ruling set in motion and prints its id, such as `D4.1`. See [Follow-ups and supersession](#follow-ups-and-supersession).
- `update CID [--what TEXT] [--task NAME]... [--no-tasks] [--party TEXT] [--next TEXT]` changes an open or implemented follow-up. `--task` replaces the whole list.
- `implemented CID --evidence TEXT [--at TIME]`, `verified CID --evidence TEXT [--at TIME]`, `resolve CID --outcome TEXT [--at TIME]` and `drop CID --reason TEXT [--at TIME]` move a follow-up along.
- `supersede ID --by ID [--reason TEXT] [--drop-open] [--at TIME]` records that a later ruling replaced a decision in force.
- `obligations [--json]` prints what is still owed after a ruling, or the data a project report reads.
- `edit ID [--question TEXT] [recommendation flags] [--why TEXT] [--now TEXT] [--example TEXT] [--option TEXT]... [--no-options] [--step TEXT]... [--no-steps] [--if-wait TEXT] [--tradeoff TEXT] [--block NAME]... [--no-blocks] [--after ID]... [--no-after]` changes an unseen open ask or standing choice. After `shown`, only `blocks` and `after` on open asks can change. `--option`, `--step`, `--block` and `--after` replace the whole list; `--no-options`, `--no-steps`, `--no-blocks` and `--no-after` empty it. Pass an empty value, as in `--example=`, to clear a text field.
- `replace ID <edit flags> [--at TIME]` revises an open ask. For example, `replace D4 --option "Ship now" --option "Wait for review" --recommend a --because "Nothing waits."` keeps the other fields and prints the next number. New options, or an older free-text recommendation, need it restated. In one save it closes D4 without a ruling, links `supersededBy.by` on D4 to the new ask and `replaces` back to D4, and moves open asks waiting on D4 to the new number. Publish, print `card` for the new number, show it and record `shown`. A reply to D4 cannot answer this new question. For a shown standing choice, record a later owner ruling and use `supersede`.
- `publication [--document | --file] [--check]` returns the file path, its content revision, the last published revision, URL, readiness and next action. Use `--file` when discovery finds only local delivery. `--check` refuses a missing or outdated page. If the ledger changed during upload, publish the latest file to the same destination and retry.
- `publish URL --revision HASH` confirms the adapter uploaded the exact file identified by `publication`. `publish (URL | --clear)` only sets or clears the address. Replace the whole page after changes and never edit it by hand or add status to it.
- `publish-notes (URL | --clear)` records where the owner can open the notes, so the page and each card link them. Until then both give a notes file's path as text, since a link to a file opens nothing on a published page. Pass the address of the one page `render --notes` writes, or an address holding `{id}` where a host serves each file, such as `https://example.test/repo/decisions/{id}.md`; the decision's id takes that place.
- `link LABEL (URL | --remove)` adds a named link to the page's "See also" line, under the counts, for a page the owner needs beside this one, such as the archive of a decisions page kept by hand. A label names the page in at most 8 words; the same label again replaces its address, and `--remove` drops it. The page carries at most 5.
- `render [--notes] [--out FILE]` writes `decisions.md` beside the ledger, or to `--out`, and prints its path. Under "Waiting on you" it gives each open ask's card, in [priority order](#priority-order); under "Decided without you", one line per standing choice; under "Rulings", one table row per closed entry, newest first, with the decision whole and the ruling cut at 160 characters. A replaced ask names its successor without a ruling. A notes file is never printed: the page links it once `publish-notes` recorded an address, and otherwise gives its path. `list --json` gives a ruling in full. The page's last line says it is rendered and that an edit made on it is lost. When an address is published, `render` also prints one `note:` line on standard error naming the page to replace, and saying when decisions have notes the owner cannot open.
  - `render --notes` writes `decisions-notes.md` instead: every notes file as one page, each under a heading with its decision's id and question, for a host that publishes pages and not files. Publish it and record its address with `publish-notes`; after a notes file changes, render and replace that page again.
- `list [--status STATUS]... [--unshown] [--not-shown-in WHERE] [--json]` prints one line per entry, the open asks first in [priority order](#priority-order) and the rest as recorded, and nothing when the ledger is empty. `--status` takes `open`, `answered`, `withdrawn`, `standing`, `vetoed` or `superseded`. `--unshown` keeps the open asks and standing choices whose card is not yet shown, and marks a claimed one `claimed, delivery unconfirmed`. `--not-shown-in` keeps the open asks and standing choices whose last `shown --where` does not contain WHERE, such as this thread's id, so in a new thread it returns the cards shown only in an earlier one. A card last shown on the page that is still the ledger's `published` address is not returned, whatever thread asks: that page is the owner's document. Once `publish` records another address or `--clear` removes it, the card is returned again. `--json` prints whole entries, every field and ruling included, with each `shown.where`.
- `check` validates the ledger and replacement links, counts entries and names each replaced ask and its successor. It flags open asks that predate card fields or have stale `--after` lists.
- `summary` prints the summary line.
- `migrate` moves the ledger to [version 8](#a-ledger-from-an-earlier-version). `renumber ID` repairs a record [after a merge](#after-a-merge).

`decisions.py` with no arguments prints every command; `decisions.py <command> --help` gives one command's flags.

## Follow-ups and supersession

A ruling is the owner's words and nothing else. What it set in motion is a follow-up, recorded apart from it in the entry's `consequences`, each with an id made of the decision's and a number: `D4.1`, `D4.2`. The owner's counts never include one: an ask the owner answered stays `answered` while its work or referral is owed.

| Kind | Records | Moves through | Needs |
| --- | --- | --- | --- |
| `work` | approved work | `open`, `implemented`, `verified` | `--what`; `--task` for each place it is tracked |
| `referral` | a hand-off to someone outside the owner and the run | `open`, `resolved` | `--what`, `--party` (who is responsible), `--next` (the next action and who takes it) |
| `none` | the reason nothing follows | `resolved` at once | `--what` |

Either of the first two can be `dropped` from `open` or `implemented`. A `--task` is stored as given: `<rootSlug>/<task>` for a task of an orchestrated run, or a ticket or pull request address. `consequence` takes an answered ask, a vetoed choice or a standing choice, and refuses an open ask (answer it first), a withdrawn one and one a later ruling replaced. An entry cannot hold a `none` beside live work or a referral: drop one first.

**Implemented is not verified.** `implemented` takes the evidence of the change, such as a commit or pull request. `verified` takes the evidence of a check that is not the change, such as a test run and its result, the rendered result or a reviewer's pass, and refuses text that repeats the evidence of the change. Evidence is at least three words and cannot be only claims such as `done`, `tested` or `works`. The words cannot prove the check ran; they give the owner a claim to check. Work that is implemented and not verified is `awaiting-proof`.

**Missing action links.** An answered ask that held tasks up (`--block`) and records no follow-up is flagged, and so is open work that names no task, ticket or pull request. A ruling made before follow-ups were tracked has `consequences: null` and is never flagged; the first follow-up recorded on it makes the list.

**Supersession.** `supersede OLD --by NEW`, or `answer NEW --supersedes OLD`, names the later ruling, an answered ask or a vetoed choice whose ruling is not earlier than the old decision's. OLD must be in force: an answered ask or a standing choice. A standing choice becomes `superseded` and leaves the "decided without you" count; an answered ask stays `answered` with `supersededBy` set, so its ruling still counts and shows in history. Neither takes a new follow-up. The command refuses while OLD owes an open or implemented follow-up, unless you pass `--drop-open`, which only `supersede` takes and which drops each as "Replaced by NEW"; record what NEW sets in motion with `consequence NEW`.

### What a report reads

`obligations --json` prints one object. `counts` holds `open`, `answered`, `decided`, `unshown` (the owner's counts, unchanged by follow-ups), `followUps`, `toDo`, `awaitingProof`, `referred`, `missingLinks` and `superseded`. `followUps` lists each follow-up that is open or implemented, the oldest ruling first, as `id`, `decision`, `question`, `kind`, `stage` (`to-do`, `awaiting-proof` or `referred`), `state`, `what`, `tasks`, `party`, `next`, `ruled`, `where`, `added`, `implemented` (`at` and `evidence`, or null), `flags` and `superseded`. `missingLinks` lists each answered ask that held work up and records nothing, and each owed piece of work without a task, as `decision`, `consequence` (null for the first), `question`, `blocks` and `reason`. `list --json` gives every entry whole, with its `consequences` and `supersededBy`. A Python caller imports `follow_ups(ledger)`, which returns `(owed, missing)` as the same two lists, and `counts(ledger)`.

## Claimed cards

A claimed card is held for sending, and nothing yet confirms that it arrived. It still counts as not yet shown, its wording cannot change, and `answer` refuses it. Never send it again before you check:

1. While the run that claimed it is open, confirm the delivery with that run's `reconcile-card`. The run keeps its own record of the claim, so `shown D4 --where` refuses until that run is gone.
2. When that run is gone, look where the card was meant to go. If the card is there, record the place with `shown D4 --where`.
3. If it is not there, send what `card D4` prints, then record where with `shown D4 --where`.

## Priority order

Open asks have one order. `card`, `list`, `render` and `summary` print them in it, and no flag changes it. One ask comes before another by the first of these rules that tells them apart:

1. Its answer lets a task start now, and the other's does not.
2. More tasks wait on its answer: the tasks it blocks and every task that depends on those.
3. Its answer lets more tasks start now.
4. It has more `--block` names.
5. It was added earlier; between two added at the same moment, it has the lower id.

Then each ask is placed after every open ask its `--after` names, which moves those ahead of it.

Rules 1 to 3 count the tasks of orchestrated runs. The recorder of each run (`orchestrating-work`) keeps `decision-weights.json` in the run's workspace, `.orchestrate/<run>/` at the root of the repository that holds the ledger. The file lists each task that still has work to do, with whether only an owner decision could keep it from starting and which tasks wait behind it. A block written `<rootSlug>/<task>` is matched to it. A task that two open asks block starts on neither answer alone, so it counts under rule 2 for both and under rule 3 for neither. A block that no run knows counts only under rule 4, as every block does in a repository with no run.

You set nothing in this order by hand. To move a decision up, record what really waits on it with `--block`.

## Word caps

A card is read in a minute, so `add`, `edit` and `replace` refuse a field with more words than its cap:

- `--question`: 30
- `--recommendation`: 35
- `--why`: 40
- `--now`: 40
- `--example`: 60
- `--tradeoff`: 40
- `--if-wait`: 40
- `--option`: 30 each, at most 26
- `--step`: 40 each, at most 5

A recommendation built from an option and `--because` has the `--recommendation` cap. All the fields of an ask together hold at most 170 words, or 210 with an example, plus 30 for each option beyond the fourth. On a refusal, cut the named field to what the choice turns on and move the rest to the notes file.

## A ledger from an earlier version

At `schemaVersion` 7 `decisions.json` holds every entry. At 8 it holds only the page's settings, and each entry is a record, `decisions/<id>.json` beside its notes file; a save writes only the records that changed and keeps no `.bak`. Never edit a record by hand except as After a merge says. Only `migrate` moves a ledger from 7 to 8. A record keeps each option's parts, and its card prints the recommendation from the flagged option. A form's `tags`, `supersedes_part`, `in_example` and an ask's `supersedes` need version 8, as do `--choice` and `--supersedes-part`; every other command works the same on both. First update these skills in every checkout that uses the ledger: an older copy refuses version 8, which holds a run's launches. `migrate` refuses while an open card is claimed, while a copy in the repository is older, or if a card the owner saw would print other text. It turns a recommendation that starts with a letter into the flag on that option and any other into `no_recommendation`, and gives an answer that names a letter its choice; every card prints as before. It keeps the old file as `decisions.json.bak`. Commit `decisions.json` and the records together.

Every command still reads versions 1 to 6, and the first command that saves rewrites one as version 7. It changes nothing an entry held.

Version 1 stored each card as free text. Every command still reads such a file. The first command that saves rewrites it as version 7, moves each earlier card into that entry's notes file under "Card as first shown", and prints one `note:` line on standard error; `decisions.json.bak` holds the file as it was. Commit the rewritten ledger and the new notes files together.

The earlier entries keep their question, options, status and rulings. The owner can answer an ask they saw as it stands. To complete a legacy ask flagged by `check`, pass all missing fields together, including `--why` and `--now`. Use `edit` if unseen or `replace` if shown. Show the resulting card under its own number.

## The summary line

`summary` prints one of these forms and names up to three recent replacements, such as `D4 replaced by D7`. Details points to the document or the Markdown file. Run `publication --check` before sharing it.

- `Decisions: 3 open, 2 blocking (D1 blocks demo/final-check, D3 blocks lint, D3 blocks docs); 2 decided without you, 1 not yet shown. Details: https://example.test/decisions`
- `Decisions: 1 open, 0 blocking; 2 decided without you, 0 not yet shown. Details: …`, when no open ask blocks anything.
- `Decisions: none open; 1 decided without you, 0 not yet shown. Details: /repo/.nthplusio-skills/decisions.md`, when nothing is open and a choice stands. The standing count stays even when every card was shown.
- `Decisions: 2 open, 0 blocking; 0 decided without you, 2 not yet shown (1 claimed, delivery unconfirmed). Details: …`, when a card was claimed for sending and nothing confirms it arrived.
- `Decisions: none open.` alone only when nothing is open, no choice stands and nothing is owed after a ruling, so nothing waits to be shown either.
- `Decisions: none open; 0 decided without you, 0 not yet shown; 2 follow-ups open (1 awaiting proof, 1 with an outside party), 1 missing an action link. Details: …`, when a ruling left work or a referral owed. The follow-up part follows "not yet shown" and appears only when something is owed or missing a link, so a ledger that tracks none prints the line it always did.

"Blocking" counts open asks with at least one `--block`. "Decided without you" counts standing choices. "Not yet shown" counts open asks and standing choices whose card has not been marked shown, claimed ones included. Follow-ups count in no other number: an answered ask is counted once, as answered. The blocked names follow the [priority order](#priority-order), and after three the line counts the rest, as in `and 2 more`.

## Refusals and what to do

A refusal is one line on standard error starting `error: `. If the message says the ledger was saved but the page failed, repair the destination and run `render` without repeating the change.

- `answer` on an ask not recorded as shown: show the card, run `shown ID --where …`, then record the owner's answer to that card. If a reply names a replaced number, get a fresh answer for the current number the refusal names.
- `answer` on an answered ask: the owner changed their mind. `add` a new ask, or record a new standing choice whose `--why` says the owner changed the ruling, and quote the new ruling in its notes file.
- `answer` on a `decided` entry, or `veto` on an ask: use the other command.
- `edit` on an answered, withdrawn or vetoed entry: `add` a new entry instead.
- `answer D1 needs the owner's own words`: pass the ruling; blank text counts as missing.
- A ledger that does not fit the schema, or is not valid JSON: the message names the field at fault and, when one exists, the `.bak` copy from before the last save. Restore that copy rather than editing the file by hand.
- A repeated id, a record that says it is another decision, a `nextId` not above every id, or Git's conflict markers: a merge did this. Follow the message and [After a merge](#after-a-merge).
- `consequence` on an open ask: the owner has not ruled, so there is nothing yet to set in motion; show the card, record the ruling with `answer`, then record the follow-up.
- `--evidence for implemented D4.1 only claims the result`: say what was run or seen, in at least three words, such as `PR 14 merged to main` or `ran npm test, 41 passed`. `--evidence repeats the evidence of the change`: verification is a different check from the change.
- `D4.1 is open; work is verified only after it is implemented`: run `implemented` first. `implemented` and `verified` take work; `resolve` takes a referral.
- `D4 still owes D4.1`: settle each follow-up the old decision owes, or pass `--drop-open` to `supersede`. `D12 is not the later ruling`: the replacing ruling is dated before the decision it would replace; check the pair.
- `shown needs --where`: pass the place the owner saw the cards.
- `--after D9 names no entry`, `names an entry that is answered` or `would make a circle`: `--after` takes the id of another open ask that does not already wait on this one. Leave out one that is closed; it orders nothing.
- `--why is 52 words and a card gives it 40`, or another message naming a flag: cut that field, or pass the missing one, and run the command again. See [Word caps](#word-caps).
- `the page carries at most 5 links`: drop one with `link LABEL --remove`. A label over 8 words names the page too fully; what it says goes in a notes file.
- `add no longer takes a card`: pass the fields; the script builds the card.
- `import needs --at`, or `import needs how the decision was closed`: `import` records only a closed decision. Pass when it closed and the owner's words or the reason it was dropped; record one that is still open with `add`.
- `... is not inside a Git repository`: pass `--ledger` with a `decisions.json` path, such as one in your working directory.
