# Worked examples

These come from a real record, with names made generic. For a full record, see
[`../assets/example-record.md`](../assets/example-record.md).

## A decision brought to the owner

The editor passes the fields; `add` prints the id:

```bash
D=<this skill>/scripts/decisions.py
python3 -B $D add --question "Should a saved layout show the latest version of a Book, or the version it was saved with?" \
  --recommendation "Always show the latest published version, never a draft." \
  --why "Books are becoming their own saved definitions so they can be reused, and lane 5 needs a rule for which version a layout shows." \
  --now "The definitions reader returns the latest published version. No meeting and no design source rules on versions." \
  --option "Always the latest published version, never a draft. A Book edit reaches every layout at once." \
  --option "Pin the version the layout was saved with. Every layout is republished after each Book edit." \
  --tradeoff "Rolling back a layout alone won't restore the exact Books it showed then." \
  --block "lane 5 saving and loading"
# prints D4
python3 -B $D notes D4
# prints .nthplusio-skills/decisions/D4.md; write the sources checked there
python3 -B $D card D4
```

The sources checked go in the notes file, under its Evidence heading:

```markdown
- Meetings 10-22 and 10-30: no ruling on versions.
- The design reference: no versioning.
- `ops/definitions/get.ts:10-23`: the definitions reader returns the published head.
- Research: https://example.org/threads/T-research-l1
```

`card D4` prints the card to show the owner:

```markdown
**D4. Should a saved layout show the latest version of a Book, or the version it was saved with?**

**Recommendation:** Always show the latest published version, never a draft.

- **Why it's asked:** Books are becoming their own saved definitions so they can be reused, and lane 5 needs a rule for which version a layout shows.
- **Now:** The definitions reader returns the latest published version. No meeting and no design source rules on versions.
- **Options:**
  - (a) Always the latest published version, never a draft. A Book edit reaches every layout at once.
  - (b) Pin the version the layout was saved with. Every layout is republished after each Book edit.
- **Tradeoff:** Rolling back a layout alone won't restore the exact Books it showed then.
- **Holding up:** `lane 5 saving and loading`
- **Detail:** `.nthplusio-skills/decisions/D4.md`
```

In an orchestrated run whose root slug is `layout-rebuild`, the block for its
`save-load` task is `--block layout-rebuild/save-load`.

Show the card once, then `shown D4 --where <link to that reply>`. Later replies
give only the line `decisions.py summary` prints.

## The owner rules

```bash
python3 -B $D answer D4 --ruling "A, as recommended. Lane 5 builds saving and loading on it." \
  --source owner --at 2026-11-05T14:10:00-06:00 --where https://example.org/threads/T-orchestrator/12
```

The overview moves D4 to Owner ruled as one row, with the owner's words cut to
one line, and adds the ruling to History. The record gets no ruling row.

## A ruling that changes the recommendation

The owner's words carry it:
`answer D5 --source owner --where 'owner message' --ruling "Yes: books will be reused, so a book gets its own definition. This replaces the 'not yet' recommendation."`

## An answer open to veto

```bash
python3 -B $D add --kind decided --question "A source row maps to exactly one entry" \
  --why "Research: meeting 10-30 at 06:34 rules it, and the registration code already deletes a source's other mappings."
# prints D6; the citations and the research link go in the file this prints
python3 -B $D notes D6
python3 -B $D add --kind decided --question "One active Book per Spine" \
  --why "Decided by me: a Spine shows one Book at a time for now. Reversible: the definition format allows more later."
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
