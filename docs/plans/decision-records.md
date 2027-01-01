# Decisions are checked records that any agent can look up

## Problem

On a long run the lead and its workers lose track of what the owner decided. The ledger records nearly every ruling. It fails at three later steps: checking the card before the owner sees it, linking a ruling to the earlier ones it changes, and getting the ruling to the worker who needs it.

Evidence comes from a copy of one project's ledger, measured on 30 December 2026 after a 12-day run. The project is private, so the examples below are invented.

| Failure | Evidence |
| --- | --- |
| The ledger is too large to read | 857 decisions in one 1.6 MB file, 766 of them in force. One line per decision in force is about 120,000 characters. `list` prints about 95 KB, and `decision-needed` tells agents to run it before every ask. |
| Cards skip the template | 539 of 818 asks have no options or steps; they came in through `import`. Three recommendations name no option. A recommendation is free text, so it can reword the option it picks. |
| Options are capped | `ITEM_CAPS` refuses a fifth option, the card holds 170 words, and the recorder's reply reader in `amp_cards.py` accepts only the letters a to d. |
| The owner's choice is not data | 78 of 259 answers to cards with options do not start with a letter. One answer added an instruction that no option offered. The recorder dropped it and asked again two days later. |
| Supersession is a second command | One ruling's notes said it replaced four earlier decisions. The ledger showed them in force for 11 days. |
| Part of a decision cannot be superseded | About ten later rulings change one named part of an earlier decision. The ledger can only supersede the whole decision, so the earlier one reads as fully in force. |
| Few rulings reach workers | Fewer than 100 of the 766 decisions in force appear in any task's brief. At least 11 of those read as a bare reply such as `D750a`, with no question or option text. |
| Documents go stale | One design document cites 14 superseded decisions. |
| Approved work is not scheduled | 98 approved follow-ups are open, 34 with no task. |

## Design

### One record per decision

Each decision is one JSON file, `.nthplusio-skills/decisions/D25.json`, beside its notes file `D25.md`. Only `decisions.py` writes it. `decisions.json` keeps the page settings and no entries. `load()` assembles the same ledger the callers read today, so the five skills that ship the script need no change for storage alone.

- A save writes one record. A change that touches two decisions is stored once, on the newer one, so no save can leave a half-linked pair.
- A new id is taken by creating its file exclusively, so two branches that each add a decision conflict on one file name and not inside a shared file.
- The recorder's token hashes the records' digests in place of the ledger file's bytes.

Records are JSON and not Markdown front matter. The script uses only the standard library, which has no YAML parser. The owner's words contain quotes, colons and line breaks. Agents edit Markdown freely, and a record must stay script-written.

### The record

```json
{
  "id": "D1",
  "template": "choice",
  "tags": ["release", "reporting"],
  "status": "answered",

  "ask": {
    "question": "Backfill the 41,200 existing orders before Friday's release, or ship with new orders only?",
    "why": "Finance asked for a tax region on every order, and the backfill cannot finish before Friday's cutoff.",
    "now": "The tax-region column is live in staging; only new orders fill it.",
    "example": "Order 88231, placed 2 November in Ohio.",
    "options": [
      {
        "text": "Backfill first.",
        "then": "Takes about 6 hours and moves the release to Monday.",
        "in_example": "Counts under Ohio on day one."
      },
      {
        "text": "Ship now and backfill next week.",
        "then": "Regional reports are incomplete for about a week.",
        "in_example": "Left out of Ohio's total until the backfill runs.",
        "recommended": {
          "because": "The release stays on date.",
          "gives_up": "One week of incomplete regional reports."
        }
      },
      {
        "text": "Never backfill.",
        "then": "Breaks Q4 tax filing for older orders."
      }
    ],
    "blocks": ["release/cut-release-branch"],
    "after": [],
    "supersedes": [],
    "supersedes_part": []
  },

  "shown": {"where": "<link to the card>", "at": "2026-12-14T16:05:00Z"},
  "ruling": {"choice": 1, "words": "D1b", "where": "<link to the owner's message>", "at": "2026-12-14T16:40:00Z"},
  "holds": "Ship now and backfill next week.",
  "consequences": []
}
```

Three rules keep a card from disagreeing with itself:

- **The recommendation is a flag on an option, with its reason inside.** At most one option carries `recommended`. With none, the form needs `no_recommendation` and a reason. The card prints the option's own text, so no recommendation text is stored.
- **No free text names an option by letter.** What an option does to the example lives in that option.
- **The ruling stores the option's position.** That is safe because the options are locked once the card is shown.

`holds` is one sentence saying what is now true. For a picked option it is the option's text. When the owner answers in their own words, the lead writes it and shows it to the owner once, as it does a decided choice. The owner's words stay in `ruling.words` and win if the two differ.

### The ask is the only part an agent writes freely

| Part | Written by | When | Then |
| --- | --- | --- | --- |
| `ask`, `template`, `tags` | The agent, as a form | `submit` | Locked once the card is shown |
| `id`, `status` | The script | On save | Never edited by hand |
| `shown` | The recorder's delivery check, or `shown --where` | Delivery confirmed | Fixed |
| `ruling` | `answer` | The owner replies | The owner's words, never rewritten |
| `holds` | The script, from the chosen option | With the ruling | Lead-written and shown once after an answer in the owner's own words |
| `consequences` | The lead | After the ruling | Tracked until verified |

`template` decides what `ask` must hold:

| Template | For | `ask` must hold |
| --- | --- | --- |
| `choice` | Picking between options | Two or more options, each with `then` |
| `approval` | Yes or hold | Exactly two options, approve and hold |
| `action` | Something only the owner can do | Exact steps, and what happens if they wait |
| `direction` | Something the owner said unprompted | No `ask`. It starts at `ruling` with the owner's words, and `holds` is shown once |
| `decided` | A choice the lead made | The choice as one sentence, who made it, why, and how to undo it |

Options have no fixed count. A card letters them a to z, each option keeps its word cap, and a card with more than six prints them as a table. `submit` reports every problem at once.

### States

Each part being filled in moves the decision one state.

| State | Means | Leaves by |
| --- | --- | --- |
| Draft | A form in progress; nothing is saved | `submit` passes every check: Open. A check fails: nothing is saved, and every problem is listed |
| Open | Saved with a number; wording can still change | Delivery confirmed: Shown. Withdrawn: Closed |
| Shown | The owner saw this exact wording; it is locked | The owner picks an option: In force. The owner answers in their own words: To confirm. Withdrawn or reworded: Closed, and a reworded card starts again at Open under a new number |
| To confirm | The ruling is recorded; the lead's sentence for `holds` is not yet shown | Shown without a veto: In force |
| In force | Work may rest on it | A later decision supersedes a named part: Partly superseded. A later decision supersedes all of it: Superseded |
| Partly superseded | Still in force except the named part | A later decision supersedes the rest: Superseded |
| Superseded | History, linked to its replacement | Nothing |
| Closed | No ruling was recorded | Nothing |

A decided choice goes from Draft to In force and leaves it by a veto. To confirm and Partly superseded are new. The others exist today under these or other names.

### Links and precedence

A decision declares what it supersedes when it is written or answered: `supersedes` for a whole decision and `supersedes_part` with the part named in a few words. The links take effect in the save that records the ruling. A newer decision never outranks an older one without a link. When two seem to conflict, the lead links them or asks the owner.

Whether work may rest on a decision stays a yes or no, as `in_force` gives it today. A part named in free text cannot drive the checks that reopen criteria, so a partly superseded decision is in force and its reader is shown the later decision beside it.

Candidates for a link are the decisions the new one cites, plus the three closest by text. They go into the existing `review-decisions --reconsider` list. There is no separate triage step. In a replay of the 81 supersessions in the measured ledger, cited decisions found 61 with 1,587 candidates in all, while the 15 closest by text found 59 with about 12,000.

### Lookups

Nobody loads the whole ledger. Each command returns a bounded answer and has a default output cap.

| Command | Returns | Replaces |
| --- | --- | --- |
| `find "<words>"`, `find --tag <tag>` | Decisions in force that match, one line each | `list` piped through `grep` |
| `show D25` | The card, the ruling and its links | `list --json` filtered by hand |
| `show D25 --full` | Also the notes file | `cat` on the notes file |
| `trace D25` | What it superseded and what has changed it since | Reading notes for "replaces" |
| `for-task <run>/<task>` | The decisions a brief must carry | Nothing today |
| `check --docs <path>` | Citations of superseded decisions | Nothing today |

`decision-needed` stops telling agents to run `list` before every ask. `summary` and `find` cover that.

Tags are optional and free-form at first. A fixed list per project waits until there is evidence that agents keep one up.

### Briefs and workers

A ruling line in a brief gives the question and what holds:

```text
Today:  - D1 answered [3fa2c81b90de]: D1b
After:  - D1 Backfill the 41,200 existing orders before Friday's release, or ship with new
          orders only? Holds: Ship now and backfill next week.
```

A brief's criteria block is hashed, and a changed hash marks the brief stale. Each issued brief therefore records the block format it was written in, so the new line does not invalidate briefs already sent. Decisions found by tag go in a separate snapshot outside the hashed block. That snapshot goes stale only when a decision it quotes changes.

A worker in its own checkout cannot see the lead's unpushed ledger. Its brief carries the text of the decisions it needs. A worker proposes a decision with a structured `Decisions:` line in its handoff, as it reports `Findings:` today, and the lead records or rejects it. The lead stays the only writer.

### Upgrade

The script refuses a ledger newer than itself, and today the first save by a newer copy rewrites the file. One upgraded worker could therefore stop the lead from launching anything. So:

- Every new field ships in one schema version, 8.
- `migrate` is an explicit command. No save upgrades a ledger.
- `migrate` refuses while a card is claimed. For each open card already shown, it proves the card prints the same text before and after, because the recorder matches a reply to that text.
- A recommendation that starts with a letter becomes the flag on that option. One that names no option becomes `no_recommendation`.

## Examples

These sketch the commands on the invented release decision above.

**A form that fails.** Two options are flagged and one has no consequence.

```text
$ decisions.py submit form.json
Not saved. 2 problems:
  options[0] and options[1] are both recommended. Flag one, or none with no_recommendation.
  options[2] has no "then". Say what happens if the owner picks it.
```

**The card.** The recommendation is the option's own text and its reason.

```text
D1. Backfill the 41,200 existing orders before Friday's release, or ship with new orders only?
Recommendation: (b) Ship now and backfill next week. The release stays on date.
```

**An answer in the owner's own words.**

```text
$ decisions.py answer D1 --choice other \
    --holds "Backfill this quarter's orders before the release and the rest next week." \
    --words "Neither. Do this quarter first, the rest can wait." --where <message>
D1 answered. To confirm. Show once:
  "D1: I read your answer as: backfill this quarter's orders before the release
   and the rest next week. Reply 'no' to correct it."
```

**A ruling that supersedes an earlier one.**

```text
$ decisions.py answer D9 --choice 0 --supersedes D1 --words "D9a" --where <message>
D9 answered. Superseded: D1.
Still resting on D1:
  docs/release-plan.md:12 cites D1
  D1.1 "Backfill older orders next week" is open
```

**A trace.**

```text
$ decisions.py trace D4
D4  in force, partly superseded
  Regional reports close at 18:00 and include every order placed that day.
  D12 (20 Dec) supersedes: the closing time. Holds: Reports close at 20:00.
```

**A document check.**

```text
$ decisions.py check --docs docs/
docs/release-plan.md:12  cites D1, which D9 superseded
```

## Work, in order

### Pull request 1: cards and replies, no format change

Lands after #179, which edits the same brief block.

- `add` takes `--recommend LETTER --because TEXT` and builds the recommendation from that option's text. It reports every problem at once.
- The four-option limit goes, and the card's word cap grows with the option count. The recorder's reply reader accepts every letter on the card.
- `answer` takes `--supersedes ID`, which records the ruling and the supersession in one save.
- A brief's ruling line gives the question and the chosen option's text. Issued briefs record their block format.

### Pull request 2: the record format

- Records move to one file each, in one commit that changes nothing else. `load()` returning the same ledger proves it.
- Schema version 8 adds option objects, `recommended`, `ruling.choice`, `holds`, `tags`, `supersedes_part` and the templates.
- `new` and `submit` replace `add` and its flags. Callers and references move in the same pull request.
- `migrate`, rehearsed on a copy of the measured ledger.

### Pull request 3: lookups and briefs

- `find`, `show`, `trace` and `for-task`, with output caps.
- Tagged decisions reach briefs as a snapshot. Worker proposals come back in the handoff.
- Link candidates feed `review-decisions --reconsider`.
- `decision-needed` and `orchestrating-work` drop the instructions these commands replace.

### Pull request 4: checks

- `check --docs` flags citations of superseded decisions, and the recorder flags an active criterion that names one.
- A ruling recorded this turn needs a follow-up or a recorded "nothing follows" before the lead stops. Older rulings stay as `obligations` reports them.

### Not in this plan

- A glossary and term records generated from decisions. They need their own plan, built on `GLOSSARY.md` and the map that `auditing-ontology` (#176) can keep.
- Merging with the business-rules registry, which has its own approval process.
- Renaming the script, a committed launcher for it, and a second agent that reviews options before the owner sees a card. No measurement supports them yet.

## Acceptance criteria

Pull request 1:

- [ ] A card with five options saves, prints letters a to e, and the recorder accepts a reply of `D7e`.
- [ ] `add` with two faults names both in one refusal.
- [ ] A card's recommendation always begins with the text of one of its options.
- [ ] `answer D9 --supersedes D1` leaves D1 superseded by D9 after one save, and refuses when `supersede` would.
- [ ] A brief issued before the change is not reported stale after it.

Pull request 2:

- [ ] Before and after the storage commit, `load()` returns equal ledgers for every fixture and for the rehearsal copy.
- [ ] `submit` refuses two recommended options, an option without `then`, and a `choice` with one option.
- [ ] No save changes `schemaVersion`. Only `migrate` does.
- [ ] `migrate` refuses while a card is claimed, and every open shown card prints byte-identical text before and after.
- [ ] Two branches that each add a decision merge with a conflict on one file name, and `check` names the repair.

Pull request 3:

- [ ] On the rehearsal copy, no lookup prints more than its cap by default.
- [ ] `trace` on a partly superseded decision names the part and the later decision.
- [ ] A new ruling under a tag does not make a brief stale unless that brief quotes a decision the ruling supersedes.
- [ ] A worker's `Decisions:` line reaches the lead's review list, and nothing a worker writes changes the ledger.

Pull request 4:

- [ ] `check --docs` exits 1 on a document citing a superseded decision and names the file, line and replacement.
- [ ] The lead cannot stop with a ruling from this turn that has neither a follow-up nor "nothing follows".

## How to verify

`npm run verify` on each pull request. Each new regression test must fail on the code before its change.

Pull request 2 also needs the rehearsal: run `migrate` on a copy of the measured ledger kept outside this repository, then `check`, and compare every card's printed text.

Pull requests 1 and 3 change what `decision-needed` and `orchestrating-work` tell agents, so run their trials as `distribution/agent-evaluation.md` describes.

## Risks

- **Reply binding.** The recorder matches the owner's reply to the card's printed text. Any change to how a shown card prints breaks that for open cards. `migrate` checks it, and pull request 1 leaves shown cards alone.
- **Installed older copies.** A copy at version 7 refuses a version 8 ledger and holds every launch. The upgrade notes must say to update every checkout that writes the ledger before running `migrate`.
- **More ceremony for the lead.** An earlier complaint was that recorder bookkeeping crowded out the lead's thinking. Each pull request must remove an instruction or a command's output for each one it adds, and pull request 3's trials compare the lead's reading load before and after.
- **The reason can still be weak.** A flag ties the reason to one option. It does not show the reasoning is sound.
- **Many small files.** A ledger of 857 decisions becomes 857 records beside 820 notes files. Loading the single file takes 0.12 seconds today; the rehearsal must show loading the records stays under a second.

## Decisions

The owner decided these on 30 December 2026:

| Decision | Alternative rejected |
| --- | --- |
| Each decision is its own file, linked by tags, dependencies and supersession | One ledger file that holds every entry |
| A command-line tool with templates and checks is the only way a decision is written | Cards assembled by hand or from free flags |
| No fixed limit on options | The limit of four |
| The recommendation is a flag on an option, with its reason inside | Recommendation text, or an index beside the options |

These came from an independent review of the first draft, and the owner has not ruled on them one by one:

| Decision | Alternative rejected |
| --- | --- |
| JSON records written by the script | Markdown front matter, which the script cannot parse and agents edit freely |
| Links declared on the newer decision and applied with the ruling | A mandatory review of the 15 closest decisions after every ruling |
| `holds` taken from the chosen option | A sentence the lead writes for every ruling |
| Workers propose in the handoff | Workers running the tool against a ledger they cannot see |
| One schema version and an explicit `migrate` | Upgrading on the first save |
| The field is `holds`, the grouping is `tags`, and the link is `supersedes_part` | `rule`, `topics` and `amends`, which collide with the business-rules registry, `decisionAreas` and the glossary's Avoid list for Supersede |

Earlier decisions in this repository's ledger that this plan changes. Each needs the owner's ruling, recorded with `supersede`, before pull request 2:

- **D4 and D7**: every skill uses one decisions file. The ledger stays one per repository; its entries move to one file each.
- **D38**: a card's word caps are fixed. The card's total grows with the option count.
- **D11**: a repeated id after a merge is repaired by hand. Ids taken by exclusive create change that repair.
- **D37**: an older ledger is rewritten on its first save. `migrate` replaces that.
- **The 27 December choice** in [decision-ledger-state.md](decision-ledger-state.md) not to add a field that older copies refuse to read. Version 8 adds several, behind `migrate`.
