# The decision ledger says which decisions are in force and which cards arrived

## Problem

The ledger module never answers "is this decision in force?" or "did the owner see this card?", so each skill works it out from raw fields.

The second answer was wrong outside the recorder. Before it sends a card, the recorder claims it by writing a fixed phrase as the place it was shown. Only the recorder knew that phrase proves no delivery. On a throwaway repository, with a card claimed and never delivered:

| Reader | What it did |
| --- | --- |
| `summary`, `card --unshown` | Counted the card as shown and printed nothing to show |
| `answer` | Recorded a ruling on it |
| Consolidation check | Let an ADR rest on a choice shown only by a claim; the recorder refused the same document |

PR review accepted any place as proof that a card was shown, the phrase included.

## Design

```python
decisions.in_force(entry)   # "ruling" (the owner's answer), "choice" (the lead's, still standing) or None
decisions.delivered(entry)  # the owner was shown this card
decisions.claimed(entry)    # held for sending, delivery unconfirmed
```

[`GLOSSARY.md`](../../GLOSSARY.md) defines both terms. Callers keep their extra conditions, such as needing the owner's message. Code that explains why a decision no longer counts, such as "superseded by D9", still reads the details.

A claim keeps its form in the file. Only `decisions.py` holds the phrase, so the format can change later without touching callers.

## Work, in order

### Pull request 1: claimed cards

This changes behavior.

- A claimed card counts as not yet shown, and `summary` and `list` name it separately. `card --unshown` names it without printing it, so no one sends it twice.
- `answer` and PR review refuse a claimed card and say how to confirm it. The consolidation check refuses a standing choice whose card is only claimed.
- `shown --claim` makes a claim. `shown --where` refuses the phrase.
- The recorder calls `decisions.delivered`; its own copy is deleted.

### Pull request 2: decisions in force

No behavior changes. Checks that rebuild "in force" from status fields call `decisions.in_force`. Existing tests pass unedited.

Checks that ask something else still read the fields:

- `quality.apply_vetoes` and `quality.Rulings` also follow vetoes and replacements.
- `quality.ruling_gap` tests for a veto first, and its callers report a replacement by name.
- `launch_policy` compares the ruling's words with the recorded policy.
- `run.py` looks for disputed originals, vetoes included.

## Acceptance criteria

Pull request 1:

- [x] With a card claimed and not delivered, `summary` counts it as not yet shown and names the claim, and `card --unshown` prints no copy of it.
- [x] `answer`, PR review and the consolidation check refuse it, and accept it once `shown --where` records its place.
- [x] The claim phrase appears in no script but `decisions.py` and its copies.
- [x] A veto still needs no delivered card, and an ADR may still rest on an answered ask, as in the recorder.

Pull request 2:

- [x] A direct test covers `in_force` for every kind and status, superseded entries included.
- [x] No script outside `decisions.py` rebuilds that answer from status fields.
- [x] The existing evals pass unedited.

## How to verify

`npm run verify`. The new regression tests must fail on the code before the fix.

## Risks

- A ledger saved earlier may hold an answer to a card that was only claimed. PR review now refuses it until someone records where the card was shown. `shown --where` works on an answered ask.
- `decisions.py` reads the lead's record beside the ledger to tell whether the run that claimed a card is still open. When that record is missing or unreadable, it treats the claim as abandoned.

## Decisions

The owner agreed to all of these on 27 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| Count a claimed card as not yet shown and list it separately | Print it again, which sends the same card twice |
| Refuse rulings on claimed cards | Accept them, although nothing shows the owner saw the card |
| Keep the claim's form in the file | A new field, which older installed copies would refuse to read |
| Fix first, then restructure | One pull request, which mixes behavior with structure |
| Two kinds of decision in force | One yes or no, which hides whose decision it is |
| Clear an abandoned claim with `shown --where` | A separate release command |
| Refuse `shown --where` while the run that claimed the card is open | Accept it, which leaves the owner's answer impossible to record |
