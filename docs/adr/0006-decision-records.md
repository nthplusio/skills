# Keep each decision as its own checked record behind one ledger

Status: Accepted

## Context

On a 12-day run one project's ledger grew to 857 decisions in a single 1.6 MB file. Agents could no longer read it before asking, more than half of its asks had entered without options, and a recommendation written as free text could disagree with the option it named. On 14 December 2026 the owner had ruled that every skill uses one decisions file, which ruled out splitting it.

## Decision

The owner replaced that ruling on 31 December 2026 (D74a). Each repository keeps one ledger that every skill reads, `.nthplusio-skills/decisions.json`, and each decision is one script-written JSON file under it. A decision is saved only from a form the script checks.

A ledger changes format only through an explicit `migrate` command (D78). Until it runs, the upgraded script reads and writes the single-file format. A project with no ledger starts in the new format with its first saved decision (D88).

## Consequences

The script supports both layouts, and a change to either must keep a ledger written before it loading and saving unchanged. Two branches that each add a decision conflict on one file name, and `check` names the repair. `migrate` refuses while a card is claimed and leaves every open card already shown byte-identical, so a team chooses when to move. A repository that never runs `migrate` keeps its one file.
