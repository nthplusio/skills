# Keeping decisions in the ledger

The project's owner decisions live in one ledger per repository,
by default `.nthplusio-skills/decisions.json` at its root. Every skill that asks this owner uses the same file, so the record, the
overview and `decision-needed` never disagree. Write it only with this skill's
copy of `decision-needed`'s script:

```bash
python3 -B <this skill>/scripts/decisions.py <command> [--ledger PATH]
```

`--ledger` has two uses: naming that file when a command runs from outside the
repository, and naming the ledger of a project in no Git repository. Pass it
to every command, `record.py` included, in those cases only. `record.py`
refuses a second ledger. Use `configuring-skills` to choose the shared file. `decisions.py --help` and `<command> --help` list
every flag; [`document.md`](document.md#decisions) maps each place a decision
could sit in an older record to its state here.

## Bring one question to the owner

1. Run `summary` and `find <words> --all`, with words for the topic at hand, so
   you never ask again what is open or answered.
2. `new --template choice` prints a form. Fill `question`, `why`, `now`, one
   `options` entry per real alternative (`text` and `then`, without a letter),
   `recommended` on one, and `blocks` with each thing it holds up:
   `<rootSlug>/<task>` for a task of an orchestrated run, a plain name for
   anything else, none when nothing waits. For what only the owner can do, use
   `--template action`, with `steps` and `if_wait`. `submit <form>` saves it
   and prints the id, such as `D4`. [`examples.md`](examples.md) shows one
   filled in.
3. The fields hold only what the owner needs in order to choose. `submit`
   refuses an ask that lacks a recommendation, why, now, or its options or
   steps, and a field over its word cap, and names each fault. Run `notes D4`
   and write the rest in the file it prints: the sources checked with
   citations, the evidence, what was ruled out, and what you need to act on each
   answer.
4. Follow `decision-needed` until `publication --check` passes. Run `card D4` and show the owner the text it prints, once. Never write a
   card yourself. Then run `shown D4 --where <link to that reply>`.
5. Draw the overview again with `record.py overview`.

In every later reply, run `summary` and give its line exactly as printed. Show
a card again only when `decision-needed` says so. Its `list` flags return the
cards its rules name.

## Record what happens next

| Event | Command |
| --- | --- |
| You decide a reversible, in-scope question | `submit` a `decided` form: the choice in `decided`, `by` "the editor", `why` and `undo` |
| Research settles a question | The same with `by` "research", then `notes <id>` and write the citations and the research link in the file it prints |
| The owner answers an ask | `answer D4 --source owner --ruling-file <the owner's words> --at <time with offset> --where <their message>`; it refuses until the current card is recorded `shown`. On a version 8 ledger, words that do more than pick one option also take `--choice <letter, or other> --holds "<what now holds>"`; show the line it prints and record `shown` |
| The owner vetoes a standing choice | `veto D7 --ruling-file <the owner's words> --where <their message>`; `submit` an ask if the question is still open |
| The work an ask holds up changes | `edit D4 --block <name>` (replaces the list) or `edit D4 --no-blocks` |
| An ask's card must change, including an incomplete legacy card | Change the form `new --from D4` prints. Use `edit D4 <form>` before delivery, `replace D4 <form>` after `shown`. Show `card` for the new number it prints, then record `shown` for that number. |
| An ask stops mattering | `withdraw D4 --reason "<why, and what replaced it>"`; the overview lists it under Stopped. `submit` and `withdraw` take `--at` when it happened earlier |
| The decision page or its notes change | Follow `decision-needed` to refresh the page and notes and record publication. Publishing the project overview does not count. |
| The owner needs another page beside the overview, such as an archive of older decisions | `link "<its name>" <its URL>`; the overview lists it under its title |
| A decision was closed before the ledger held it | Fill a form, then `import <form> --ruling "<the owner's own words>" --at <time with offset> [--id D19]`, or `--withdrawn "<why>"` for one that was stopped; a `direction` form holds the words and takes only `--at`. A version 7 ledger takes `import --question "<what was decided>"` in place of the form |

A ruling is answered once. When the owner changes their mind, `submit` a new ask or
choice that quotes the new ruling. `decisions.py` refuses with one line starting
`error:` and saves nothing; follow what it says. Never edit the ledger by hand:
`record.py check` fails on a ledger `decisions.py` refuses, and names the field.

A ledger written before cards had fields still loads. The first command that
saves it rewrites it in today's shape, moves each earlier card into that
entry's notes file, and prints one `note:` line saying so.
