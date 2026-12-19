# The decisions ledger

`scripts/decisions.py` keeps the ledger. Run it as `python3 -B <this skill>/scripts/decisions.py <command>`. It needs Python 3.9 or later and nothing else.

- [Where the ledger is](#where-the-ledger-is)
- [After a merge](#after-a-merge)
- [Commands](#commands)
- [Priority order](#priority-order)
- [Word caps](#word-caps)
- [A ledger from an earlier version](#a-ledger-from-an-earlier-version)
- [The summary line](#the-summary-line)
- [Refusals and what to do](#refusals-and-what-to-do)

## Where the ledger is

A repository has one ledger: `.nthplusio-skills/decisions.json` at the root of its Git repository, the file every command uses when you pass no `--ledger`. Every skill records owner decisions there. `tracking-projects` and `orchestrating-work` read this same file and keep no list of their own; a run's recorder holds a task when an open ask blocks `<rootSlug>/<task>`, with `rootSlug` from the run's `plan.json`. A run has no `decisions.json` of its own.

Every command takes `--ledger PATH`, for a ledger outside a Git repository, where there is no default and every command refuses until you pass it. A ledger that does not exist yet holds no decisions; the first save creates it and its directory. Each save keeps the previous file as `decisions.json.bak` beside it.

One ledger serves every skill inside one access boundary. Confidentiality comes before sharing across the repository: decisions that not everyone with the repository may read get their own ledger, at a path outside the repository when needed, passed with `--ledger` every time. Restrict that file once, as with `chmod 600`. No file the script writes is more open than the ledger: each save keeps the ledger's permissions, and the backup, a new notes file and the rendered pages take them too.

Each decision can have a notes file, `decisions/<id>.md` beside the ledger, so `.nthplusio-skills/decisions/D4.md` for the default ledger. The directory takes the ledger file's name without `.json`, so a ledger passed as `--ledger release.json` keeps its notes in `release/`. It holds what the card leaves out. The script creates it and the card names it; what goes in it is yours to write.

Commit the ledger with the work it belongs to: the repository tracks `decisions.json` and the notes files in Git, and ignores `decisions.json.bak`, `decisions.json.tmp` and the two rendered pages, `decisions.md` and `decisions-notes.md`, which `render` writes from them.

## After a merge

Two branches can each add `D7`. Every command refuses a ledger with a repeated id, or with a `nextId` that is not above every id, and names the id, as in `entries[7].id repeats D7`; a file that still holds Git's conflict markers is refused too. Do not restore `decisions.json.bak`: it is not tracked and holds only this side's last save, so it loses both branches' new entries. Repair the file itself:

1. Delete any conflict-marker lines (`<<<<<<<`, `=======`, `>>>>>>>`) and keep the entries of both sides. Give each entry from the branch merged in that repeats an id the next free number, starting above the highest id in the file, rename its notes file, when it has one, to the new id, and correct any `--after` that named it. Two branches that each wrote `decisions/D7.md` conflict there too: keep both files, one under each id.
2. Set `nextId` one above the highest id.
3. Run `check` until it prints ok, then tell the owner which ids changed.

## Commands

A flag value that starts with `-` needs the `--flag=VALUE` form. Ids are `D1`, `D2` and so on, never reused. Each command exits 0 on success and 1 on a refusal.

- `add --question TEXT [--kind ask|decided] [--recommendation TEXT] [--why TEXT] [--now TEXT] [--example TEXT] [--option TEXT]... [--step TEXT]... [--if-wait TEXT] [--tradeoff TEXT] [--block NAME]... [--after ID]... [--at TIME]` records a decision and prints its id, such as `D4`, and nothing else. `--kind` defaults to `ask`.
  - An ask needs a `--question` ending in a question mark, `--recommendation`, `--why`, `--now`, and either two or more `--option` or one or more `--step`, never both. `--if-wait` goes with `--step`. Write each option without a letter; the card letters them in the order passed.
  - A `decided` entry, a choice you made without asking, takes `--question`, holding the choice as one sentence, and `--why`, and no other field and no `--block`.
  - Repeat `--block` for each piece of work that waits on the answer. Write a task of an orchestrated run as `<rootSlug>/<task>`, such as `decision-ledger/final-check`, since every run in the repository has a `final-check`.
  - Repeat `--after` for each open ask the owner should answer before this one, because its answer may settle or change this one. It names another open ask, and two asks cannot wait on each other.
  - `--level LEVEL --row ROW --policy-version N [--criterion ID]... [--evidence TEXT]...` record how `orchestrating-work`'s determination policy routed the choice; its `determination.py assess` prints exactly these flags, with `--kind`. The first three go together. The entry's `determination` holds them with the actor, `owner` for an ask and `lead` for a decided entry, and `--why` holds the rationale. `list --json` shows it. An entry added without them has a `determination` of null.
  - An entry that breaks one of these rules or a [word cap](#word-caps) is refused, and the message names the flag.
- `import --question TEXT (--ruling TEXT | --ruling-file FILE | --withdrawn REASON) --at TIME [--kind ask|decided] [--id ID] [--where TEXT]` records a decision that was closed before the ledger held it, such as one on a page kept by hand, and prints its id. It takes none of a card's fields, since nobody rules on it again; the page shows it as one row under Rulings.
  - `--question` is what was decided, as one sentence of at most 30 words. `--ruling` holds the owner's own words, and the entry is `answered`, or `vetoed` with `--kind decided`. `--withdrawn` holds the reason an ask was dropped unanswered.
  - `--at` is required: when the owner ruled, with its offset.
  - `--id D19` keeps the number the owner already knows the decision by. It must not be in the ledger. Later ids continue above the highest one.
  - Put the old card and its evidence in the notes file `notes ID` prints, when you will need them again.
  - A decision still open, or a choice that still stands, is recorded with `add`.
- `card (ID... | --unshown)` prints the card of each entry, built from its fields, with the open asks in [priority order](#priority-order) whatever order the ids come in; put that text in the reply unchanged. With more than one ask open, each open ask's card has a **Priority** line, such as `2 of 3. Holds up 1 thing.`, and an **Answer first** line when its `--after` names an ask that is still open. `--unshown` prints every open ask and standing choice not yet shown. Asks come first, then choices made without asking, one line each under **Decided without you**. A card whose entry has a notes file ends with a **Detail** line naming it.
- `notes ID` creates the entry's notes file with the headings Evidence, Ruled out, and What each answer sets in motion, and prints its path. A file that exists is left as it is. It does not change the ledger, so the card stays shown.
- `shown (ID... | --all) --where TEXT [--at TIME]` marks cards as put in front of the owner, now or at `--at`. `--where` is required and names the place: a link to the reply, the thread's link or id, or the published page's address. `--all` marks every open ask and standing choice not yet shown.
- `answer ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT]` records the owner's ruling on an open ask, in their words. It refuses an ask whose current card is not recorded as shown, since the owner would be ruling on a card they did not see: show the card, record it with `shown`, then answer. `veto` has no such check. `--at` must carry an offset, such as `2026-12-14T09:30:00-06:00`; the default is now.
- `veto ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT]` records the owner's veto of a choice you made, in their words. When the choice recorded the criteria it affects, the command names them, as in `D3 vetoed; work resting on C1, C2 is invalid until checked again`: reopen every check that covers them. No other entry changes, and neither does the evidence it holds.
- `withdraw ID --reason TEXT [--at TIME]` closes an open ask that no longer matters.

`--at` on `add`, `shown`, `answer`, `veto` and `withdraw` records when it happened, such as when you move an older record's decisions into the ledger. It must carry an offset, such as `2026-12-14T09:30:00-06:00` or `2026-12-14T15:30:00Z`, and defaults to now.
- `edit ID [--question TEXT] [--recommendation TEXT] [--why TEXT] [--now TEXT] [--example TEXT] [--option TEXT]... [--no-options] [--step TEXT]... [--no-steps] [--if-wait TEXT] [--tradeoff TEXT] [--block NAME]... [--no-blocks] [--after ID]... [--no-after]` changes an open ask or a standing choice. `--option`, `--step`, `--block` and `--after` replace the whole list; `--no-options`, `--no-steps`, `--no-blocks` and `--no-after` empty it. Pass an empty value, as in `--example=`, to clear a text field. The changed entry must pass the same rules as `add`. A change to any field but `--block` and `--after` marks the card not yet shown, and the command says so: print it with `card` and show it again.
- `publish (URL | --clear)` records where the owner can open the rendered ledger, so the summary line links it. That page holds the file `render` writes and nothing else: replace its whole content after each change, and never edit it by hand or add status to it.
- `publish-notes (URL | --clear)` records where the owner can open the notes, so the page and each card link them. Until then both give a notes file's path as text, since a link to a file opens nothing on a published page. Pass the address of the one page `render --notes` writes, or an address holding `{id}` where a host serves each file, such as `https://example.test/repo/decisions/{id}.md`; the decision's id takes that place.
- `link LABEL (URL | --remove)` adds a named link to the page's "See also" line, under the counts, for a page the owner needs beside this one, such as the archive of a decisions page kept by hand. A label names the page in at most 8 words; the same label again replaces its address, and `--remove` drops it. The page carries at most 5.
- `render [--notes] [--out FILE]` writes `decisions.md` beside the ledger, or to `--out`, and prints its path. Under "Waiting on you" it gives each open ask's card, in [priority order](#priority-order); under "Decided without you", one line per standing choice; under "Rulings", one table row per answered, vetoed or withdrawn entry, newest first, with the decision whole and the ruling cut at 160 characters. A notes file is never printed: the page links it once `publish-notes` recorded an address, and otherwise gives its path. `list --json` gives a ruling in full. The page's last line says it is rendered and that an edit made on it is lost. When an address is published, `render` also prints one `note:` line on standard error naming the page to replace, and saying when decisions have notes the owner cannot open.
  - `render --notes` writes `decisions-notes.md` instead: every notes file as one page, each under a heading with its decision's id and question, for a host that publishes pages and not files. Publish it and record its address with `publish-notes`; after a notes file changes, render and replace that page again.
- `list [--status STATUS]... [--unshown] [--not-shown-in WHERE] [--json]` prints one line per entry, the open asks first in [priority order](#priority-order) and the rest as recorded, and nothing when the ledger is empty. `--status` takes `open`, `answered`, `withdrawn`, `standing` or `vetoed`. `--unshown` keeps the open asks and standing choices whose card is not yet shown. `--not-shown-in` keeps the open asks and standing choices whose last `shown --where` does not contain WHERE, such as this thread's id, so in a new thread it returns the cards shown only in an earlier one. A card last shown on the page that is still the ledger's `published` address is not returned, whatever thread asks: that page is the owner's document. Once `publish` records another address or `--clear` removes it, the card is returned again. `--json` prints whole entries, every field and ruling included, with each `shown.where`.
- `check` confirms the ledger fits its schema and counts its entries. A second line names any open ask recorded before cards had fields, and one names an open ask whose `--after` no longer fits.
- `summary` prints the summary line.

`decisions.py` with no arguments prints every command; `decisions.py <command> --help` gives one command's flags.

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

A card is read in a minute, so `add` and `edit` refuse a field with more words than its cap:

- `--question`: 30
- `--recommendation`: 35
- `--why`: 40
- `--now`: 40
- `--example`: 60
- `--tradeoff`: 40
- `--if-wait`: 40
- `--option`: 30 each, at most 4
- `--step`: 40 each, at most 5

All the fields of an ask together hold at most 170 words, or 210 with an example. On a refusal, cut the named field to what the choice turns on and move the rest to the notes file.

## A ledger from an earlier version

Today's file is `schemaVersion` 5. Version 4 lacked each entry's `determination`, version 3 also lacked each entry's `after`, and version 2 also lacked the page's links and the address of published notes: every command still reads each of them, and the first command that saves rewrites it as version 5, gives each entry a `determination` of null, changes nothing an entry held, and prints one `note:` line on standard error.

Version 1 stored each card as free text. Every command still reads such a file. The first command that saves rewrites it as version 5, moves each earlier card into that entry's notes file under "Card as first shown", and prints one `note:` line on standard error; `decisions.json.bak` holds the file as it was. Commit the rewritten ledger and the new notes files together.

The earlier entries keep their question, options, status and rulings, and an ask the owner already saw is answered as it stands. An open ask among them has no `--why` or `--now`, so its card is incomplete: `check` names each one. Give it its fields with one `edit` that passes every field an ask needs, then print the new card and show it.

## The summary line

`summary` prints one of these forms. Details is the published address when one is recorded, otherwise the ledger's path.

- `Decisions: 3 open, 2 blocking (D1 blocks demo/final-check, D3 blocks lint, D3 blocks docs); 2 decided without you, 1 not yet shown. Details: https://example.test/decisions`
- `Decisions: 1 open, 0 blocking; 2 decided without you, 0 not yet shown. Details: …`, when no open ask blocks anything.
- `Decisions: none open; 1 decided without you, 0 not yet shown. Details: /repo/.nthplusio-skills/decisions.json`, when nothing is open and a choice stands. The standing count stays even when every card was shown.
- `Decisions: none open.` alone only when nothing is open and no choice stands, so nothing waits to be shown either.

"Blocking" counts open asks with at least one `--block`. "Decided without you" counts standing choices. "Not yet shown" counts open asks and standing choices whose card has not been marked shown. The blocked names follow the [priority order](#priority-order), and after three the line counts the rest, as in `and 2 more`.

## Refusals and what to do

A refusal is one line on standard error starting `error: `, and nothing is saved.

- `answer` on an ask whose card is not recorded as shown, as after an `edit` to its question: show the card, run `shown ID --where …`, then answer.
- `answer` on an answered ask: the owner changed their mind. `add` a new ask, or record a new standing choice whose `--why` says the owner changed the ruling, and quote the new ruling in its notes file.
- `answer` on a `decided` entry, or `veto` on an ask: use the other command.
- `edit` on an answered, withdrawn or vetoed entry: `add` a new entry instead.
- `answer D1 needs the owner's own words`: pass the ruling; blank text counts as missing.
- A ledger that does not fit the schema, or is not valid JSON: the message names the field at fault and, when one exists, the `.bak` copy from before the last save. Restore that copy rather than editing the file by hand.
- A repeated id, a `nextId` not above every id, or Git's conflict markers: a merge did this, and the message says how to repair the file itself, as [After a merge](#after-a-merge) does. It never names the `.bak`, which would lose both branches' entries.
- `shown needs --where`: pass the place the owner saw the cards.
- `--after D9 names no entry`, `names an entry that is answered` or `would make a circle`: `--after` takes the id of another open ask that does not already wait on this one. Leave out one that is closed; it orders nothing.
- `--why is 52 words and a card gives it 40`, or another message naming a flag: cut that field, or pass the missing one, and run the command again. See [Word caps](#word-caps).
- `the page carries at most 5 links`: drop one with `link LABEL --remove`. A label over 8 words names the page too fully; what it says goes in a notes file.
- `add no longer takes a card`: pass the fields; the script builds the card.
- `import needs --at`, or `import needs how the decision was closed`: `import` records only a closed decision. Pass when it closed and the owner's words or the reason it was dropped; record one that is still open with `add`.
- `... is not inside a Git repository`: pass `--ledger` with a `decisions.json` path, such as one in your working directory.
