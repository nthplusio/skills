# Worked examples

The names and content here are invented. For a full record, see
[`../assets/example-record.md`](../assets/example-record.md).

## A decision brought to the owner

`new --template choice > ask.json` prints a blank form. The editor fills it:

```json
{
  "template": "choice",
  "question": "Should a reprinted packing slip show today's prices, or the prices the order was placed at?",
  "why": "Lane 5 is building reprints and needs a rule for which prices a slip shows.",
  "now": "Reprints read the live price list. No meeting and no design source rules on it.",
  "options": [
    {"text": "Show the prices the order was placed at.", "then": "Each order stores its prices.",
     "recommended": {"because": "A reprint then matches what the buyer agreed to.",
                     "gives_up": "Orders placed before this change can't be reprinted exactly."}},
    {"text": "Show today's prices.", "then": "A reprint can differ from the invoice."}
  ],
  "blocks": ["lane 5 reprints"]
}
```

```bash
D=<this skill>/scripts/decisions.py
python3 -B $D submit ask.json   # prints D4
python3 -B $D notes D4          # prints the notes file; write the sources checked there
python3 -B $D card D4
```

The sources checked go in the notes file, under its Evidence heading:

```markdown
- Meetings 03-02 and 03-09: no ruling on reprint prices.
- The design reference: no reprint screen.
- `orders/slip.ts:18-31`: a slip reads the live price list.
- Research: https://example.org/threads/T-research-l5
```

`card D4` prints the card to show the owner:

```markdown
**D4. Should a reprinted packing slip show today's prices, or the prices the order was placed at?**

**Recommendation:** (a) Show the prices the order was placed at. Each order stores its prices. A reprint then matches what the buyer agreed to.

- **Why it's asked:** Lane 5 is building reprints and needs a rule for which prices a slip shows.
- **Now:** Reprints read the live price list. No meeting and no design source rules on it.
- **Options:**
  - (a) Show the prices the order was placed at. Each order stores its prices.
  - (b) Show today's prices. A reprint can differ from the invoice.
- **Tradeoff:** Orders placed before this change can't be reprinted exactly.
- **Holding up:** `lane 5 reprints`
- **Detail:** `.nthplusio-skills/decisions/D4.md`
```

In an orchestrated run whose root slug is `order-desk`, the block for its
`reprint` task is `order-desk/reprint`.

Show the card once, then `shown D4 --where <link to that reply>`. Later replies
give only the line `decisions.py summary` prints.

## The owner rules

```bash
python3 -B $D answer D4 --ruling "A, as recommended. Lane 5 builds reprints on it." \
  --choice a --holds "A reprint shows the prices the order was placed at, and lane 5 builds on that." \
  --source owner --at 2026-11-05T14:10:00-06:00 --where https://example.org/threads/T-orchestrator/12
python3 -B $D shown D4 --where https://example.org/threads/T-orchestrator/13   # after showing the line it printed
```

The words add an instruction, so a new or version 8 ledger holds them only
once the owner has seen what now holds. A version 7 ledger takes the command
without `--choice` and `--holds`.

The overview moves D4 to Owner ruled as one row, with the owner's words cut to
one line, and adds the ruling to History. The record gets no ruling row.

## A ruling that changes the recommendation

The owner's words carry it:
`answer D5 --source owner --where 'owner message' --ruling "Yes: shops will share price lists, so a list gets its own record. This replaces the 'not yet' recommendation." --choice other --holds "A price list gets its own record."`, then show its line and record `shown D5`.

## An answer open to veto

A choice made without asking goes on the `decided` form:

```json
{"template": "decided", "decided": "An order has exactly one packing slip.",
 "by": "research", "why": "The 03-09 meeting rules it at 06:34.",
 "undo": "Allow several slips per order in the schema."}
```

```bash
python3 -B $D submit slip.json   # prints D6
python3 -B $D notes D6           # write the citations and the research link in this file
```

When the editor chooses, `by` is `"the editor"` and `why` says why it is
reversible. When the owner vetoes one, `veto D6 --ruling "<their words>"`, and
submit a new ask when the question is still open.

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
