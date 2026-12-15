# Worked examples

These come from a real record, with names made generic. For a full record, see
[`../assets/example-record.md`](../assets/example-record.md).

## A decision brought to the owner

The card, in a scratch file such as `/tmp/D-book.md`, filled from the
decision-item template:

```markdown
**Should a saved layout show the latest version of a Book, or the version it was saved with?**

- **Context:** Books are becoming their own saved definitions so they can be reused, and a layout needs a rule for which version it shows.
  - Our definitions reader already returns the published head (`ops/definitions/get.ts:10-23`).
- **Sources checked:** meetings 10-22 and 10-30 (no ruling on versions); the design reference (no versioning); `ops/definitions/get.ts:10-23`. No source rules on it. ([research](https://example.org/threads/T-research-l1))
- **Options:** A: always the latest *published* version, never a draft. B: pin the version the layout was saved with.
- **Recommendation:** A, the latest published version.
- **Why:** pinning would force every layout to be republished after each Book edit. **Tradeoff:** rolling back a layout alone won't restore the exact Books it showed then.
- **Holding up:** `lane 5 saving and loading`, lane 5's saving and loading piece.
```

```bash
D=<this skill>/scripts/decisions.py
python3 -B $D add --question "Should a saved layout show the latest version of a Book, or the version it was saved with?" \
  --card-file /tmp/D-book.md --recommendation "A, the latest published version" \
  --option "A: always the latest published version" --option "B: pin the saved version" --block "lane 5 saving and loading"
# prints D4; put "D4." in the card's title, then
python3 -B $D edit D4 --card-file /tmp/D-book.md
```

In an orchestrated run whose root slug is `layout-rebuild`, the block for its
`save-load` task is `--block layout-rebuild/save-load`, and the card's Holding up
names `` `layout-rebuild/save-load` `` the same way.

Show the card once, then `shown D4 --where <link to that reply>`. Later replies
give only the line `decisions.py summary` prints.

## The owner rules

```bash
python3 -B $D answer D4 --ruling "A, as recommended. Lane 5 builds saving and loading on it." \
  --at 2026-11-05T14:10:00-06:00 --where https://example.org/threads/T-orchestrator/12
```

The overview moves D4 to Owner ruled with the owner's words, keeps the card
beneath them, and adds the ruling to History. The record gets no ruling row.

## A ruling that changes the recommendation

The owner's words carry it:
`answer D5 --ruling "Yes: books will be reused, so a book gets its own definition. This replaces the 'not yet' recommendation."`

## An answer open to veto

```bash
python3 -B $D add --kind decided --question "One source row to many entries" \
  --card '**One source row to many entries (research):** no. In each map table a source row maps to exactly one entry. Sources: meeting 10-30, 06:34; `registration.py:1574-1603`. ([research](https://example.org/threads/T-research-7a))'
python3 -B $D add --kind decided --question "One active Book per Spine" \
  --card "**One active Book per Spine (decided by me):** a Spine shows one Book at a time for now. Reversible: the definition format allows more later."
```

When the owner vetoes one, `veto D7 --ruling "<their words>"`, and `add` a new
ask when the question is still open.

## A worker's report to the editor

Workers send this by message; they never edit the record.

```text
Lane 3: ticket 60 delivered.
Commit: 084daf3 on layout-rebuild-plan (link).
Checks: check 476, DB 286, fixture 429/429, gitleaks clean.
CI: green on the first run (run link).
Record changes: Lane work item for ticket 60 is done; lane 3 is idle.
New question for the owner: none.
```

When a worker has a new question, it includes the question, what it checked,
and what the question holds up. The editor then routes it through
[`answering-questions.md`](answering-questions.md).
