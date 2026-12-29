# Determination: who settles a choice

Determination decides who answers an unresolved choice in a run: the worker, you as lead, or the owner. Higher levels let the lead settle more. It never grants permission to publish, spend, disclose, delete, change access or archive workers; that takes an authenticated grant.

## Set the level once at kickoff

The `orchestrate` settings hold `determination`: `low`, `balanced` (the default) or `high`. An owner's explicit level for this run overrides it. The [setup questions](kickoff.md) ask for it on a new goal and put the answer in `plan.determination`. To read the level at any other time:

```
python3 -B <this skill>/scripts/determination.py level --root <run root> [--override <level the owner gave>]
```

Store the printed `level`, `source` and `policyVersion` with the run. A later change to the settings or the policy applies to choices routed after it; recorded determinations keep the level and version that routed them.

## Route each choice

1. **Apply rulings first.** If the ledger already holds an entry on this choice, pass it with `--ruling <id> --ledger <path>`. An open ask means the owner is already asked: never settle it in the meantime. An answer, a veto or a standing choice is followed.
2. **Research facts.** A factual question is not a choice. Look it up.
3. **Classify the rest** and run `assess`:

```
python3 -B <this skill>/scripts/determination.py assess --level <run level> \
  --impact routine|difficult|minor|material|goal --criterion <id>... [--across-outcomes] \
  [--reversible "<evidence it can be undone>"] [--evidence "<other evidence>"]...
```

- `--impact routine` or `difficult` is a method that keeps the agreed outcome. `minor` or `material` changes how a criterion is met. `goal` changes the goal or breaks a commitment.
- Name every affected criterion by its stable id. None means a method; one or several picks the row. `--across-outcomes` marks a tradeoff between outcomes.
- A choice that affects a criterion without `--reversible` evidence is treated as hard to reverse.
- Unsure between impacts? Repeat `--impact`; the more consequential row applies.
- A choice spanning runs takes one `--level` per run; the least delegated applies.

The table, as the script applies it:

| Unresolved choice | Low | Balanced | High |
| --- | --- | --- | --- |
| Routine method inside an approved brief | Worker | Worker | Worker |
| Difficult method, same agreed outcome | Lead | Lead | Lead |
| Minor reversible detail affecting one criterion | Owner | Lead | Lead |
| Minor reversible choice affecting several criteria | Owner | Owner | Lead |
| Material reversible choice within one agreed criterion | Owner | Owner | Lead |
| Material tradeoff across outcomes | Owner | Owner | Owner |
| Changes the goal, breaks a commitment or is hard to reverse | Owner | Owner | Owner |

The table does not list a material choice that affects several criteria. `assess` routes it as a material tradeoff, so it goes to the owner at every level.

A difficult method still belongs to the lead, which means a judgment worker or specialist decides it, not the owner. For example, reconciling inconsistent dates needs expertise but no owner. Deciding which accuracy requirement to sacrifice to meet a deadline belongs to the owner.

## Record it in the shared ledger

`assess` prints `record` and `ledgerFlags`. Append the flags to `decisions.py add` together with the card fields `decision-needed` asks for, and pass the ledger's own path every time. Inside or outside Git, the path is explicit:

```
python3 -B <this skill>/scripts/decisions.py add --question "…" --why "…" <card fields> <ledgerFlags> --ledger <path>
```

- `record: ask` puts the choice to the owner. Work that depends on it waits for the answer.
- `record: decided` is your autonomous choice. Show its card once so the owner can veto it.
- A worker row is not recorded; the worker's handoff covers it.

The entry's `determination` holds the actor, level, policy version, row, criteria and evidence; its `why` holds the rationale. Only evidence satisfies a criterion: a determination settles who chooses, not whether the result passes.

## A veto invalidates the work resting on it

`decisions.py veto <id> --ruling "<owner's words>"` prints the criteria whose work the veto invalidates. Reopen every check that covers those criteria, then follow the ruling. Leave the evidence for other criteria alone. Never resolve an owner's question by recording your own choice over it.

## Keep confidential decisions apart

One ledger serves every skill inside one access boundary. A confidential engagement gets its own workspace and its own ledger path, outside the repository when the repository is shared more widely. Restrict the ledger file once, for example with `chmod 600`. `decisions.py` keeps its backup, notes and rendered pages at the same permissions.
