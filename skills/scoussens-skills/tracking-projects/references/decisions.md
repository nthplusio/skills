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
2. Fill [`../assets/decision-item.template.md`](../assets/decision-item.template.md)
   in a scratch file outside the record.
3. `add --question "<the question>" --card-file <card> --recommendation "<the answer>" --block <name>`
   with one `--option` per lettered option and one `--block` per thing it holds
   up. It prints the id, such as `D4`. A `--block` is `<rootSlug>/<task>` for a
   task of an orchestrated run and a plain name for everything else; leave it
   out when the card says "nothing yet".
4. Put `D4.` in the card's title and store it again with `edit D4 --card-file <card>`.
5. Run `record.py check`; it fails when the card lacks a field or the names in
   backticks under its Holding up are not exactly the ask's `blocks`.
6. Show the card to the owner once, then run `shown D4 --where <link to that reply>`.
7. Draw the overview again with `record.py overview`.

In every later reply, run `summary` and give its line exactly as printed. Show
a card again only when `decision-needed` says so. Its `list` flags return the
cards its rules name.

## Record what happens next

| Event | Command |
| --- | --- |
| You decide a reversible, in-scope question | `add --kind decided --card "<what, by whom, why, why reversible>"` |
| Research settles a question | `add --kind decided --card "<answer (research): citations and link>"` |
| The owner answers an ask | `answer D4 --ruling-file <the owner's words> --at <time with offset> --where <their message>`; it refuses until the current card is recorded `shown` |
| The owner vetoes a standing choice | `veto D7 --ruling-file <the owner's words> --where <their message>`; `add` an ask if the question is still open |
| The work an ask holds up changes | `edit D4 --block <name>` (replaces the list) or `edit D4 --no-blocks`, and the same names in backticks in the card's Holding up |
| An ask stops mattering | `withdraw D4 --reason "<why, and what replaced it>"`; the overview lists it under Stopped. `add` and `withdraw` take `--at` when it happened earlier |
| The overview is published | `publish <its URL>`, so the summary line names it |

A ruling is answered once. When the owner changes their mind, `add` a new ask or
choice that quotes the new ruling. `decisions.py` refuses with one line starting
`error:` and saves nothing; follow what it says. Never edit the ledger by hand:
`record.py check` fails on a ledger `decisions.py` refuses, and names the field.
