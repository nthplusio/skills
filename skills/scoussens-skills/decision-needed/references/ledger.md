# The decisions ledger

`scripts/decisions.py` keeps the ledger. Run it as `python3 -B <this skill>/scripts/decisions.py <command>`. It needs Python 3.9 or later and nothing else.

- [Where the ledger is](#where-the-ledger-is)
- [After a merge](#after-a-merge)
- [Commands](#commands)
- [The summary line](#the-summary-line)
- [Refusals and what to do](#refusals-and-what-to-do)

## Where the ledger is

A repository has one ledger: `.nthplusio-skills/decisions.json` at the root of its Git repository, the file every command uses when you pass no `--ledger`. Every skill records owner decisions there. `tracking-projects` and `orchestrating-work` read this same file and keep no list of their own; a run's recorder holds a task when an open ask blocks `<rootSlug>/<task>`, with `rootSlug` from the run's `plan.json`. A run has no `decisions.json` of its own.

Every command takes `--ledger PATH`, for a ledger outside a Git repository, where there is no default and every command refuses until you pass it. A ledger that does not exist yet holds no decisions; the first save creates it and its directory. Each save keeps the previous file as `decisions.json.bak` beside it.

Commit the ledger with the work it belongs to: the repository tracks `decisions.json` in Git, and ignores `decisions.json.bak`, `decisions.json.tmp` and the rendered `decisions.md`, which `render` writes from it.

## After a merge

Two branches can each add `D7`. Every command refuses a ledger with a repeated id, or with a `nextId` that is not above every id, and names the id, as in `entries[7].id repeats D7`; a file that still holds Git's conflict markers is refused too. Do not restore `decisions.json.bak`: it is not tracked and holds only this side's last save, so it loses both branches' new entries. Repair the file itself:

1. Delete any conflict-marker lines (`<<<<<<<`, `=======`, `>>>>>>>`) and keep the entries of both sides. Give each entry from the branch merged in that repeats an id the next free number, starting above the highest id in the file, and change any `D7` in its card or title to match.
2. Set `nextId` one above the highest id.
3. Run `check` until it prints ok, then tell the owner which ids changed.

## Commands

A flag value that starts with `-` needs the `--flag=VALUE` form. Ids are `D1`, `D2` and so on, never reused. Each command exits 0 on success and 1 on a refusal.

- `add --question TEXT (--card TEXT | --card-file FILE) [--kind ask|decided] [--recommendation TEXT] [--option TEXT]... [--block NAME]... [--at TIME]` records a decision and prints its id, such as `D4`, and nothing else. `--kind` defaults to `ask`; use `decided` for a choice you made without asking. Pass a card longer than one line with `--card-file` (`-` reads standard input). Repeat `--option` for each option and `--block` for each piece of work that waits on the answer; a `decided` entry takes no `--block`. Write a task of an orchestrated run as `<rootSlug>/<task>`, such as `decision-ledger/final-check`, since every run in the repository has a `final-check`. The id is known only after `add`, so put it in the card's title then and store that card with `edit ID --card-file`; before the card is shown, this changes nothing else.
- `shown (ID... | --all) --where TEXT [--at TIME]` marks cards as put in front of the owner, now or at `--at`. `--where` is required and names the place: a link to the reply, the thread's link or id, or the published page's address. `--all` marks every open ask and standing choice not yet shown.
- `answer ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT]` records the owner's ruling on an open ask, in their words. It refuses an ask whose current card is not recorded as shown, since the owner would be ruling on a card they did not see: show the card, record it with `shown`, then answer. `veto` has no such check. `--at` must carry an offset, such as `2026-12-14T09:30:00-06:00`; the default is now.
- `veto ID (--ruling TEXT | --ruling-file FILE) [--at TIME] [--where TEXT]` records the owner's veto of a choice you made, in their words.
- `withdraw ID --reason TEXT [--at TIME]` closes an open ask that no longer matters.

`--at` on `add`, `shown`, `answer`, `veto` and `withdraw` records when it happened, such as when you move an older record's decisions into the ledger. It must carry an offset, such as `2026-12-14T09:30:00-06:00` or `2026-12-14T15:30:00Z`, and defaults to now.
- `edit ID [--question TEXT] [--recommendation TEXT] [--option TEXT]... [--no-options] [--card TEXT | --card-file FILE] [--block NAME]... [--no-blocks]` changes an open ask or a standing choice. `--option` and `--block` replace the whole list; `--no-options` and `--no-blocks` empty it. A change to the question, recommendation, options or card marks the card not yet shown, and the command says so; a change to `--block` does not. The card is what the owner sees again, so pass the rewritten card with `--card-file` alongside any change to the question, recommendation or options.
- `publish (URL | --clear)` records where the owner can open the rendered ledger, so the summary line links it.
- `render [--out FILE]` writes `decisions.md` beside the ledger, or to `--out`, and prints its path. It lists open asks that block something first, then other open asks, standing choices, and the history of rulings, each with its full card.
- `list [--status STATUS]... [--unshown] [--not-shown-in WHERE] [--json]` prints one line per entry, and nothing when the ledger is empty. `--status` takes `open`, `answered`, `withdrawn`, `standing` or `vetoed`. `--unshown` keeps the open asks and standing choices whose card is not yet shown. `--not-shown-in` keeps the open asks and standing choices whose last `shown --where` does not contain WHERE, such as this thread's id, so in a new thread it returns the cards shown only in an earlier one. A card last shown on the page that is still the ledger's `published` address is not returned, whatever thread asks: that page is the owner's document. Once `publish` records another address or `--clear` removes it, the card is returned again. `--json` prints whole entries, cards and rulings included, with each `shown.where`.
- `check` confirms the ledger fits its schema and counts its entries.
- `summary` prints the summary line.

`decisions.py` with no arguments prints every command; `decisions.py <command> --help` gives one command's flags.

## The summary line

`summary` prints one of these forms. Details is the published address when one is recorded, otherwise the ledger's path.

- `Decisions: 3 open, 2 blocking (D1 blocks demo/final-check, D3 blocks lint, D3 blocks docs); 2 decided without you, 1 not yet shown. Details: https://example.test/decisions`
- `Decisions: 1 open, 0 blocking; 2 decided without you, 0 not yet shown. Details: …`, when no open ask blocks anything.
- `Decisions: none open; 1 decided without you, 0 not yet shown. Details: /repo/.nthplusio-skills/decisions.json`, when nothing is open and a choice stands. The standing count stays even when every card was shown.
- `Decisions: none open.` alone only when nothing is open and no choice stands, so nothing waits to be shown either.

"Blocking" counts open asks with at least one `--block`. "Decided without you" counts standing choices. "Not yet shown" counts open asks and standing choices whose card has not been marked shown. After three blocked names the line counts the rest, as in `and 2 more`.

## Refusals and what to do

A refusal is one line on standard error starting `error: `, and nothing is saved.

- `answer` on an ask whose card is not recorded as shown, as after an `edit` to its question: show the card, run `shown ID --where …`, then answer.
- `answer` on an answered ask: the owner changed their mind. `add` a new ask, or record a new standing choice, with the new ruling quoted in its card.
- `answer` on a `decided` entry, or `veto` on an ask: use the other command.
- `edit` on an answered, withdrawn or vetoed entry: `add` a new entry instead.
- `answer D1 needs the owner's own words`: pass the ruling; blank text counts as missing.
- A ledger that does not fit the schema, or is not valid JSON: the message names the field at fault and, when one exists, the `.bak` copy from before the last save. Restore that copy rather than editing the file by hand.
- A repeated id, a `nextId` not above every id, or Git's conflict markers: a merge did this, and the message says how to repair the file itself, as [After a merge](#after-a-merge) does. It never names the `.bak`, which would lose both branches' entries.
- `shown needs --where`: pass the place the owner saw the cards.
- `... is not inside a Git repository`: pass `--ledger` with a `decisions.json` path, such as one in your working directory.
