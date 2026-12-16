# Keeping decisions in the ledger

The project's owner decisions live in one ledger per repository,
`.nthplusio-skills/decisions.json` at its root. Every skill that asks this owner uses the same file, so the record, the
overview and `decision-needed` never disagree. Write it only with this skill's
copy of `decision-needed`'s script:

```bash
python3 -B <this skill>/scripts/decisions.py <command> [--ledger PATH]
```

`--ledger` has two uses: naming that file when a command runs from outside the
repository, and naming the ledger of a project in no Git repository. Pass it
to every command, `record.py` included, in those cases only. `record.py`
refuses a ledger that lies inside a Git repository and is not its
`.nthplusio-skills/decisions.json`. `decisions.py --help` and `<command> --help` list
every flag; [`document.md`](document.md#decisions) maps each place a decision
could sit in an older record to its state here.

## Bring one question to the owner

1. Run `list` and read the open asks and rulings, so you never ask again what
   is open or answered.
2. `add --question "<the question?>" --recommendation "<the answer, spelled out>" --why "<what made it a question, and who raised it>" --now "<where things stand today>" --option "<an alternative and its consequence>" --option "<the next one>" --tradeoff "<what the recommendation gives up>" --block <name>`
   with one `--option` per real alternative, written without a letter, and one
   `--block` per thing it holds up. It prints the id, such as `D4`. A `--block`
   is `<rootSlug>/<task>` for a task of an orchestrated run and a plain name
   for everything else; leave it out when the ask holds nothing up. For an
   action only the owner can take, pass one `--step` per step and `--if-wait`
   in place of the options.
3. The fields hold only what the owner needs in order to choose. `add` refuses
   an ask that lacks a recommendation, why, now, or its options or steps, and a
   field over its word cap, and names what to pass or cut. Run `notes D4` and
   write the rest in the file it prints: the sources checked with citations,
   the evidence, what was ruled out, and what you need to act on each answer.
4. Run `card D4` and show the owner the text it prints, once. Never write a
   card yourself. Then run `shown D4 --where <link to that reply>`.
5. Draw the overview again with `record.py overview`.

In every later reply, run `summary` and give its line exactly as printed. Show
a card again only when `decision-needed` says so. Its `list` flags return the
cards its rules name.

## Record what happens next

| Event | Command |
| --- | --- |
| You decide a reversible, in-scope question | `add --kind decided --question "<the choice, as one sentence>" --why "<Decided by me: why, and why it is reversible>"` |
| Research settles a question | `add --kind decided --question "<the answer, as one sentence>" --why "<Research: what settled it>"`, then `notes <id>` and write the citations and the research link in the file it prints |
| The owner answers an ask | `answer D4 --ruling-file <the owner's words> --at <time with offset> --where <their message>`; it refuses until the current card is recorded `shown` |
| The owner vetoes a standing choice | `veto D7 --ruling-file <the owner's words> --where <their message>`; `add` an ask if the question is still open |
| The work an ask holds up changes | `edit D4 --block <name>` (replaces the list) or `edit D4 --no-blocks` |
| An ask's card must change, or `record.py check` names the ask as recorded before cards had fields | `edit D4` with the flag of each field to set; it clears `shown`, so show the owner what `card D4` prints and run `shown` |
| An ask stops mattering | `withdraw D4 --reason "<why, and what replaced it>"`; the overview lists it under Stopped. `add` and `withdraw` take `--at` when it happened earlier |
| The overview is published | `publish <its URL>`, so the summary line names it. That page holds only what `record.py overview` writes: publish it again whole after each change and never edit it by hand |
| The owner should open a decision's notes from the overview | `render --notes`, publish the file it prints, then `publish-notes <its URL>`; the overview then links each decision's notes instead of naming the file |
| The owner needs another page beside the overview, such as an archive of older decisions | `link "<its name>" <its URL>`; the overview lists it under its title |
| A decision was closed before the ledger held it | `import --question "<what was decided>" --ruling "<the owner's own words>" --at <time with offset> [--id D19]`, or `--withdrawn "<why>"` for one that was stopped |

A ruling is answered once. When the owner changes their mind, `add` a new ask or
choice that quotes the new ruling. `decisions.py` refuses with one line starting
`error:` and saves nothing; follow what it says. Never edit the ledger by hand:
`record.py check` fails on a ledger `decisions.py` refuses, and names the field.

A ledger written before cards had fields still loads. The first command that
saves it rewrites it in today's shape, moves each earlier card into that
entry's notes file, and prints one `note:` line saying so.
