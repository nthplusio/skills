# Owner decisions in a run

A workspace has one ledger of owner decisions: `.nthplusio-skills/decisions.json` at the authorized workspace root. Every skill there writes it, `decision-needed` and `tracking-projects` included, and none keeps a list of its own. It holds every question you put to the owner and every choice you made without asking. You write it; the recorder only reads it. A run has no `decisions.json` of its own.

Write it with this skill's copy of the `decision-needed` script: `python3 -B <this skill>/scripts/decisions.py <command> --ledger <workspace-root>/.nthplusio-skills/decisions.json`. Every command `next` prints names that path. `decisions.py` with no arguments lists the commands. `decision-needed` says what goes in each field and when to show a card. Attach `ledgerFlags` from [determination](determination.md). Keep the ledger private unless sharing was authorized.

## What you record

- **A question for the owner.** `add --question … --recommendation … --why … --now … --option … --option … --block <rootSlug>/<task>`. When the ask is an action only the owner can take, pass one `--step …` per step and `--if-wait …` in place of the options. `--example …` and `--tradeoff …` are optional. Pass `--after <id>` for each open question whose answer may settle or change this one. Pass one `--block` per task of this run that must not start before the answer: the plan's `rootSlug`, a slash, and the task's `name` exactly as `plan.json` has it, such as `dark-mode/final-check`. Every run has a `final-check`, so a block without the slug holds nothing. A block that names another run's task, or anything else such as "the push", holds nothing in this run. A block that starts with this run's `<rootSlug>/` and names no task in the plan is listed under `decisions.outsidePlan`, and `next` prints a notice to correct it.
- **A choice you made without asking.** `add --kind decided --question <the choice, as one sentence> --why <who chose and why>`.
- **Only what the owner needs in order to choose.** The fields hold the question, your recommendation, why it is asked, where things stand, the options and the tradeoff. Each field has a word cap, and `add` and `edit` refuse an entry over it, naming the field to cut. Commit IDs, check records and other evidence go in the notes file.
- **What you need to act on the ruling.** `notes <id>` creates the entry's notes file, `.nthplusio-skills/decisions/<id>.md`, and prints its path. Write there which task each option dispatches or removes, the edits to `plan.json` each answer needs, and which handoffs hold the check record. Name each handoff by its path under `<workspace>/handoffs/` and leave its text there. The card names the notes file in one line; the owner's page links it once the notes are published.
- **The owner's page.** Only with publication authority, run `render` and publish the file it prints, replacing the page's whole content, as `decision-needed` says. When a decision has a notes file, publish the file `render --notes` prints the same way and record its address once with `publish-notes`, so the owner can open what a card rests on. Nothing about the run goes on that page or in a card's fields: what merged, what deployed and where each task stands are in `run.py report` and the status page (steps 8 and 9 of `SKILL.md`). What happened after a ruling goes in that decision's notes file when you will need it again.
- **A decision closed before the ledger held it.** `import --question <what was decided> --ruling <the owner's words> --at <when> --id <the number the owner knows it by>` records it as one row; `--withdrawn <reason>` in place of `--ruling` for an ask that was dropped. Use it for each closed decision on a page kept by hand, then replace that page with the rendered file.
- **That the owner saw it.** `doNow` names each entry the owner has not seen and prints two commands. Run the first, `card --unshown`, and put what it prints in your reply as printed; `card <id>` prints one card. Then run the second, `shown`, with `--where` naming your reply or this thread; `shown` refuses without it. `answer` refuses an ask whose card is not recorded as shown. An `edit` to a field of the card clears `shown`, so show the changed card again; an edit to `--block` does not.
- **The answer.** `answer <id> --ruling <the owner's words>`, unedited. `withdraw <id> --reason …` when the question stops mattering, and `veto <id> --ruling …` when the owner overturns a choice you made. Then read the entry's notes file and do what it says for that answer.

Every command that changes the ledger changes the token, so run `next` again before your next recorder write. So does a change another skill makes to the ledger. `card` and `notes` leave the token as it is.

## What the recorder does with it

- `next` gives `decisions`: the `summary` line and the `counts` of the whole ledger, `details` (the published address or the file's path), `holdingThisRun` (the ids of open questions that block a task of this run) and `outsidePlan`. Put `decisions.summary` in your reply as printed: the owner has one count and one place to look. Do not repeat the cards.
- `next` lists each task of this run an open question holds under `awaitingDecision`, with the question's ID. A held task is not `launchable`, and `reserve` and `dispatch` refuse it, on a first attempt, a retry and the final check. `status.json` shows it as `needs_decision`. The answer frees it at the next `next`.
- Every recorder write also saves `<workspace>/decision-weights.json`: each task that still has an attempt to make, whether only an owner decision could keep it from starting, and the tasks that wait behind it. `decisions.py` reads it to put the open questions in priority order: first those whose answer lets a task start now, then those more tasks wait on, as `decision-needed`'s `references/ledger.md` says under Priority order. `next` gives that order as `decisions.priority`, and `doNow`, the report and the summary line follow it. The file is found only in a workspace that is `.orchestrate/<name>/` at the root of the repository that holds the ledger.
- A task that is already running when a question names it keeps running. `next` prints a notice; whether to stop it is your call.
- When nothing runs and every task left is held, `doNow` names the decisions the run waits on. Give the owner the summary line and end your turn; the run is not settled.
- `report` gains a Decisions section covering the whole ledger, one line per entry: the summary line, the open questions with what each blocks and which of this run's tasks each holds, the choices that stand, and each ruling cut to about 160 characters. An open question that has a notes file ends with the address its notes are published at, or with that file's path when none is recorded. The ledger keeps the owner's full words.
- A receipt taken in your checkout leaves out the ledger, its backup, its two rendered pages and the notes files. They are yours and count as no task's change.
- In a repository with no ledger, `decisions` is null and the run behaves as one without decisions.

## A ledger left in the workspace

A `<workspace>/decisions.json` from an earlier version of this skill is not read. `next` prints a notice naming it: move each entry to the repository's ledger by hand with `add` and its field flags, writing each task block as `<rootSlug>/<task>`, then delete the old file.

## A ledger from before cards had fields

The recorder still reads a repository's ledger whose entries hold a free-form card, and its blocks hold tasks as before. Your first command that saves it rewrites the file and moves each earlier card into that entry's notes file. `decisions.py check` names the open questions that lack fields; give each its fields with `edit`, then show the new card.

## A ledger the recorder cannot read

A ledger that is not valid is never read as "no decisions": `decisions.fault` says what is wrong, no task starts, and `reserve` and `dispatch` refuse. Every other command still works. Follow the repair step `doNow` prints first; it quotes the refusal, which names the repair:

- **After a Git merge** (a repeated id, a `nextId` not above every id, or conflict markers in the file), repair the file itself as `decision-needed`'s `references/ledger.md` says under "After a merge": keep both sides' entries, renumber each repeated id above the highest, rename its notes file to match, set `nextId` one above it. Never restore `decisions.json.bak` here: it is untracked and holds only your side's last save, so it loses both branches' new entries.
- **Otherwise**, as when a hand edit or a cut-short write broke the file, restore `decisions.json.bak`, the copy from before the last save, then make again the one change the copy lacks.

Either way, repeat until `decisions.py check` prints ok.
