# Owner decisions in a run

A repository has one ledger of owner decisions: `.nthplusio-skills/decisions.json` at the root of the Git repository the run belongs to. Every skill there writes it, `decision-needed` and `tracking-projects` included, and none keeps a list of its own. It holds every question you put to the owner and every choice you made without asking. You write it; the recorder only reads it. A run has no `decisions.json` of its own.

Write it with this skill's copy of the `decision-needed` script: `python3 -B <this skill>/scripts/decisions.py <command> --ledger <repository>/.nthplusio-skills/decisions.json`. Every command `next` prints names that path. `decisions.py` with no arguments lists the commands. `decision-needed` says how to write a card and when to show one. Commit the ledger with the work it belongs to.

## What you record

- **A question for the owner.** `add --question … --card-file <the card> --block <rootSlug>/<task>`, with one `--block` per task of this run that must not start before the answer: the plan's `rootSlug`, a slash, and the task's `name` exactly as `plan.json` has it, such as `dark-mode/final-check`. Every run has a `final-check`, so a block without the slug holds nothing. A block that names another run's task, or anything else such as "the push", holds nothing in this run. A block that starts with this run's `<rootSlug>/` and names no task in the plan is listed under `decisions.outsidePlan`, and `next` prints a notice to correct it.
- **A choice you made without asking.** `add --kind decided --question … --card …`, the card one line saying what you chose and why.
- **That the owner saw it.** `doNow` names each entry the owner has not seen and prints the `shown` command. Show the full card once, then run it with `--where` naming your reply or this thread; `shown` refuses without it. `answer` refuses an ask whose card is not recorded as shown.
- **The answer.** `answer <id> --ruling <the owner's words>`, unedited. `withdraw <id> --reason …` when the question stops mattering, and `veto <id> --ruling …` when the owner overturns a choice you made.

Each of these changes the token, so run `next` again before your next recorder write. So does a change another skill makes to the ledger.

## What the recorder does with it

- `next` gives `decisions`: the `summary` line and the `counts` of the whole ledger, `details` (the published address or the file's path), `holdingThisRun` (the ids of open questions that block a task of this run) and `outsidePlan`. Put `decisions.summary` in your reply as printed: the owner has one count and one place to look. Do not repeat the cards.
- `next` lists each task of this run an open question holds under `awaitingDecision`, with the question's ID. A held task is not `launchable`, and `reserve` and `dispatch` refuse it, on a first attempt, a retry and the final check. `status.json` shows it as `needs_decision`. The answer frees it at the next `next`.
- A task that is already running when a question names it keeps running. `next` prints a notice; whether to stop it is your call.
- When nothing runs and every task left is held, `doNow` names the decisions the run waits on. Give the owner the summary line and end your turn; the run is not settled.
- `report` gains a Decisions section covering the whole ledger: the summary line, the open questions with what each blocks and which of this run's tasks each holds, the choices that stand, and the rulings in the owner's words.
- In a repository with no ledger, `decisions` is null and the run behaves as one without decisions.

## A ledger left in the workspace

A `<workspace>/decisions.json` from an earlier version of this skill is not read. `next` prints a notice naming it: move each entry to the repository's ledger by hand with `add`, writing each task block as `<rootSlug>/<task>`, then delete the old file.

## A ledger the recorder cannot read

A ledger that is not valid is never read as "no decisions": `decisions.fault` says what is wrong, no task starts, and `reserve` and `dispatch` refuse. Every other command still works. Follow the repair step `doNow` prints first; it quotes the refusal, which names the repair:

- **After a Git merge** (a repeated id, a `nextId` not above every id, or conflict markers in the file), repair the file itself as `decision-needed`'s `references/ledger.md` says under "After a merge": keep both sides' entries, renumber each repeated id above the highest, set `nextId` one above it. Never restore `decisions.json.bak` here: it is untracked and holds only your side's last save, so it loses both branches' new entries.
- **Otherwise**, as when a hand edit or a cut-short write broke the file, restore `decisions.json.bak`, the copy from before the last save, then make again the one change the copy lacks.

Either way, repeat until `decisions.py check` prints ok.
