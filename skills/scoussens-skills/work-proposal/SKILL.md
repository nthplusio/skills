---
name: work-proposal
description: >-
  Drafts two-page client plans and proposals that open with the one decision
  the reader has to make, with code-grounded effort, agreed commercial terms,
  and explicit unknowns, as HTML, PDF, or email-ready Markdown. Use when asked
  to scope and price work, quote a phase or epic, or write a client plan,
  proposal, SOW, or its cover email. Not for estimating one ticket, internal
  sprint planning, or timing a single change. Drafting does not authorize
  tracker edits, sending, or publication.
---

# Work proposal

A proposal is a number someone will hold you to. Everything else on the page —
the sequencing, the exclusions, the prose — exists to make that number
defensible. So the work is mostly research, and the writing is the short part.
What the reader gets is shorter still: a body of about two pages that asks for
one decision, in the format of
[references/proposal-template.md](references/proposal-template.md).

Two failures account for most bad proposals, and both happen before a word is
written. The first is estimating from ticket titles, which produces confident
numbers for work nobody has looked at. The second is inventing commercial terms
that already exist somewhere, which either undercuts an agreement the client
signed or contradicts it. Close both before drafting.

Build it in this order: learn the place, find the commercial ground, read the
code, then fill the template. A client plan that carries no price follows the same steps and
format, and says that the price is not included.

Drafting authorizes research and a draft, not tracker estimate edits, message
sends, or publication. Report discrepancies for review. Before any external
write, confirm that the user's authorization covers the content, destination,
and audience; a format choice alone does not grant that authority.

## Learn the place first

This skill knows how to write a proposal. It doesn't know this place: who the
client is, what is agreed, how work is priced, or where drafts go. Read what is
already saved for the repository or folder the proposal is for:

```bash
python3 "$SKILL_DIR/scripts/skills_config.py" get proposal \
   --declaration "$SKILL_DIR/config/proposal.section.json" --root <place>
```

Set `SKILL_DIR` to this installed skill's directory. For every value that is
missing, look in the place before asking, as
[references/configuring.md](references/configuring.md) describes. A missing
setting never stops a draft. If Python is unavailable, or the command stops on a
saved value, such as a template that has moved, read the place's
`.nthplusio-skills/config.json` directly. Use the values that still hold, and say
in your reply which one needs fixing.

Everything made for this place stays in this place: the draft, its cover email,
the technical document, and, after the user's yes, the saved settings or a
template of its own. Write nothing into the skill's folder, and carry no fact,
rate, or wording from one client's proposal into another's.

## Ask two questions and show the sheet first

Reuse known settings from the user, authorized caller, or saved setup. Ask only
unresolved consequential choices below in one message. Rates and delivery
capacity need evidence; an absent rate remains unknown, not a drafting default.

1. **Which work, and is anything already agreed?** Get the specific list — a
   tracker project, an email, a set of tickets. Ask whether the client has
   already seen a scope list, because a proposal that renames or re-groups what
   they agreed reads as a different proposal.
2. **What does the delivery team actually cost and how fast does it work?**
   Both are house facts you cannot infer. See
   [Find the commercial ground first](#find-the-commercial-ground-first).
3. **Who reads it, and in which form.** Both are settings, and `explain-to`
   owns settings. Load `explain-to` and run its step 1, the settings sheet
   (`references/settings-sheet.md` there), passing the facts below. If
   `explain-to` isn't installed, ask for the reader and the form in one line,
   with your recommendation first, and continue.
   - **The artifact.** A proposal: scoped work, priced on agreed terms, for a
     client deciding whether to fund it.
   - **The fixed settings.** Length and section order come from the template:
     a two-page body, then a one-page appendix.
   - **The open settings.** Reader, with the decision they are making as the
     evidence. The section order stays the same for every reader; the reader
     decides the words and which facts earn a place. A founder funding it
     personally wants the total, a nonprofit board wants to know what it can
     decline, and a procurement team wants line items it can compare. Output,
     with two extra outputs this skill can produce beyond chat, Markdown, and
     an HTML page: a **PDF** rendered by `scripts/html-to-pdf.sh`, seen by
     whoever receives the attachment, and an **email**, Markdown in the body,
     seen by the thread's recipients.
   - **The rule for the Why cell.** Recommend an email draft for a proposal
     under roughly 300 words and a page or PDF for cost tables. Preserve the
     requested output; if its constraints prevent a readable table, ask about
     that conflict rather than silently changing the format. Drafting does not send it.
     [references/output-formats.md](references/output-formats.md) has the
     constraint each form puts on the writing.

## Find the commercial ground first

**Do not invent a rate.** An ongoing relationship usually has one, written down
somewhere, and a proposal that quotes a different number is worse than one that
quotes nothing. For a new client, the team's own rate card takes its place. Read
what `agreements` names. When it is empty, look before asking, with the words
this place uses for its terms:

```bash
rg -il 'retainer|per (hour|day)|hourly|day rate|fixed (fee|price)|rate card|statement of work|\bSOW\b|pricing' <place>
```

Also check documents the place does not hold — prior proposals, pricing pages,
or agreements the user shared earlier in the conversation. If
an existing agreement sets a rate for additional work, quote that rate, and
apply any entitlements it grants. They are the client's already, and finding
them is worth more goodwill than any discount you invent.

When there is genuinely nothing, ask. Do not guess a market rate.

Price in the unit and currency the agreement uses: hours, days, or a fixed
price. An hourly table for a client who buys fixed prices invites an argument
about hours.

The team's delivery pace is the other half and is equally unguessable.
Published industry hours assume a delivery model that may not be this team's, and
a proposal that ignores the difference is wrong by that multiple, in either
direction. Find what a comparable past item actually took in `actuals`, or ask,
and calibrate to that.
[references/estimating.md](references/estimating.md) covers turning that into
per-item numbers.

## Ground every estimate in the code

This is where a proposal earns its accuracy, and it is the step most often
skipped. **Read the code for each item before you size it.** Ticket titles
describe intentions; the codebase decides cost, and the two disagree
constantly. In both directions:

- A "small" wording change can touch a content model, an editor, a web
  renderer, and a PDF pipeline, because the field it needs does not exist.
- A "build an integration" item can turn out half-built, with the schema,
  the service method, and the validation already in place and only a router
  missing.

Neither is visible from the tracker. Both change the number by multiples.

For each item, find the models, services, and screens it touches, and answer
three questions: what exists, what is missing, and what else breaks if it
changes. Then write down what you found. The evidence goes in a separate
document for the technical reader, and the proposal carries one sentence of it
under the cost table — *the PDF builder is already in good shape* tells the
reader why one line is cheap, and a reader who understands one number trusts
the rest.

When the work isn't in code, read whatever holds it, such as a configuration, a
runbook, or the documents it changes, and answer the same three questions. When
you can't read any of it, say so in your reply and don't present the hours as
sized from evidence.

Where a field or table already exists but nothing reads it, say so. Dead
scaffolding is common, and it is the difference between extending a mechanism
and building one.

## Price what you can, name what you cannot

Some items cannot be estimated until someone makes a decision. Averaging over
that produces a number that is wrong in a way nobody can see.

List those under **Not priced yet** in the cost section, state exactly what is
blocking them, and offer an indicative range marked as indicative. Give each
blocking decision a row in **Decisions for later** that names who owns it. A
client would far rather see *two items need half an hour of your time before we
can cost them* than a total that quietly absorbs the uncertainty.

An item is not firmly priced either while nobody has seen the system, data, or
account it depends on. Ask for a look before pricing it. When there is no time to
look, widen the range, say why, and list the access under **From your team**.

The same applies to third-party costs. Carrier fees, per-seat licences, and API
pricing move, and quoting them from memory is how a proposal acquires a number
that was true a year ago. Give the shape, mark it as needing a live quote, and
say you will confirm it.

## Look for the cost that dominates, even when it is not yours

The largest number in a proposal is often not the engineering. Content
production, data cleanup, migration, review, and training all attach to
software work and routinely exceed it.

Measure it rather than gesturing at it. Counting the words in a corpus, the
rows in a table, or the screens in a flow takes minutes and can reframe an
entire item — the software may be a fortnight while the content behind it is a
year of somebody's life. A client who learns that from your proposal will trust
the rest of it; a client who learns it three months in will not.

Naming a cost that falls outside your invoice is not scope-creep and not
someone else's problem. It is the difference between a proposal and a quote.

## Sequence by dependency, not by priority

Order the work by what makes the rest cheaper. Where one item is the surface
several others get built into, doing it first is the difference between
building those once and building them twice — and that reasoning belongs under
the stage table in one line, because it is the client's money either way.

Number the stages only where the order is real. Where items are genuinely
independent, leave the numbers off and say so under the table, because that is
what tells a client they can fund one thing this quarter and defer the rest.

Flag any item with an external deadline nobody controls — a season, a renewal,
a regulatory date. It is the one thing on the page that cannot slip, and it is
usually not the highest-priority item.

## Fill the template

Copy the document block from
[references/proposal-template.md](references/proposal-template.md), which holds
the rules, the nine sections, and the cover email. When the place's `template`
setting names a file, use that file's sections and keep the rules here. The
research maps onto the sections like this:

| What you found | Where it goes |
| --- | --- |
| The scope and the total | **What I need from you**, as one yes-or-no decision |
| Order, dependencies, and external deadlines | **How we get there** |
| Rate, effort, entitlements, third-party costs, and the client's own effort | **What it costs** |
| Access, information, and people the work waits on | **From your team**, under **What it costs** |
| Who runs the result, whose accounts it's in, and who pays for faults | **After it's live**, under **What it costs**, or **Decisions for later** when nothing is agreed |
| How the agreement treats changes | The last line of **Not included** |
| Items that wait on a decision | **Not priced yet**, plus a row in **Decisions for later** |
| Files, call sites, and design detail | A separate document for the technical reader |
| Tests run, changes since the last version, and findings outside the scope | **Appendix: background** |

Reading a codebase closely surfaces things nobody asked about — a bug, a silent
failure, a piece of data captured but never used. Put the real ones in the
appendix, stated plainly and without alarm, and say that they are outside the
proposed scope. Move one into the body only when it changes the decision, the
cost, or a top risk. Keep to findings you can point at: three real ones beat a
list of generic recommendations.

When the body runs past two pages, move detail to the appendix or the technical
document. Do not shrink the type or drop an unknown to make it fit.

Write the prose plainly whatever the format. If the `speak-clearly` skill is
available, apply it — a proposal is exactly the document where filler and
future tense do damage, because both read as hedging about a number. When the
document or its cover email goes out under a person's name and the
`writing-in-voice` skill is available, load it to draft both in whichever voice
profile the user has. The profile decides the wording; the template decides
the sections and their order. Without either skill, or when no profile exists,
write in the plain first person and continue. Do not hold the draft to set up a
profile.

## Take the theme from the project

A proposal that looks like the thing it describes reads as the client's
document rather than a vendor's template. When the project ships a design
system, use it — read the tokens, take the literal values, honour the
constraints the file documents. When it does not, derive a restrained palette
from the client's public brand, or a neutral one when you can't reach it, and
say in your reply that you chose it rather than found it.

Theme is not decoration here. It is the cheapest available signal that you
have read their work.
[references/theming-from-a-repo.md](references/theming-from-a-repo.md) covers
finding a design system and deriving a palette when there is none;
[references/output-formats.md](references/output-formats.md) covers the
constraints each delivery format puts on it.

## Check the arithmetic before you send

A proposal with a column that does not sum destroys the credibility of every
other number on the page, and it is the easiest error to make while editing
ranges by hand.

```bash
python3 "$SKILL_DIR/scripts/check-totals.py" <file> --rate <rate> --strict
```

The Python 3 script reads HTML or Markdown tables, including ranges like
`16–20` and `$1,600–$2,000`. It compares complete numeric columns with stated
totals and uses a single `Hours` or `Hrs` header to check money against the
supplied rate. For work priced by the day, add `--unit days`. For a fixed price,
leave `--rate` out, and the script checks the totals alone. It knows the `$`,
`€`, `£`, `¥`, and `₹` symbols; add `--currency <code>` for any other. It reads
`1,234.50`, and reports `1.234,50` as `UNVERIFIED`. A credit or discount row
also leaves the totals `UNVERIFIED`, so check those by hand and say so. Computed
sums alone are not verified totals. Run it after every edit pass, not once at the end.

Read the outcomes: `CHECKED` names arithmetic actually compared, `FAIL`
names a mismatch, and `UNVERIFIED` names missing or ambiguous evidence. A table
of words, such as the stages or the risks, reads `SKIPPED` beside a table that
holds figures. Failures exit nonzero; `--strict` also exits nonzero for
unverified checks, including no tables. Without `--strict`, exit 0 can include
unverified arithmetic. Resolve those gaps or record a manual calculation before
calling the proposal checked. An unpriced plan has no cost table for the script
to check, so check its figures by hand. If Python is unavailable, draft
normally and verify the arithmetic manually; report that the script was not run.

## Deliver it

Build the form agreed on the sheet. Each one changes the writing. Draft the
cover email with it, unless the email is the proposal.

| | Best for | Constraint that shapes the writing |
| --- | --- | --- |
| **HTML page** | A client who will forward a link; anything with tables | Verify destination access before uploading. Both reader themes must work |
| **PDF** | Attachments, board packs, signatures, print | Fixed width, no dark theme, page breaks are yours to control |
| **Email / Markdown** | A short proposal inside a thread | Clients strip CSS. No theme survives. Keep tables small or drop them |

Mechanics for each, including rendering a PDF with headless Chrome via
`scripts/html-to-pdf.sh`, are in
[references/output-formats.md](references/output-formats.md).
PDF export requires Bash, Python 3, and a Chrome-compatible browser; these are
not prerequisites for Markdown drafting. Report unavailable export separately
from draft completion. Inspect every rendered PDF page before delivery.

Close your reply by stating what you verified, naming the judgement calls the
user should check before sending, and listing anything you deliberately left
out.

## Do not use this skill for

- **Estimating one ticket.** Read it, look at the code, answer.
- **Internal sprint planning.** A client plan or proposal is for someone
  deciding whether to go ahead. A sprint plan is for a team already committed.
- **A pitch or capability deck.** Those sell a relationship. This proposes a
  defined body of work.

## Done when

- The body is about two pages, opens with one decision, and follows the
  template's section order. The appendix fits on one page.
- Every "done when" in the stage table names something someone can check, and the
  page names who confirms it.
- The page says what the work needs from the client, who looks after the result,
  and how an addition is priced and approved.
- Terms for faults, upkeep, and changes come from the agreement. Where it is
  silent, they are open decisions, not promises.
- Every saving in time or money rests on a measured current figure.
- The body holds no invented facts, test results, version history, tool names,
  or engineering detail.
- Everything specific to this place was found there or given by the user, and
  was written there. The skill's folder is unchanged.
- Every figure traces to a source, which the page or your reply names.
- Every rate, discount, and entitlement traces to an existing agreement, or the
  user supplied it deliberately.
- Hours reflect the delivery team's real pace, not a generic industry figure.
- Every priced item was sized after reading the code it touches, or your reply
  says that the user supplied its hours. When the research shows why the largest
  one costs what it does, a sentence under the cost table says so.
- Items that cannot yet be priced sit under **Not priced yet**, naming what
  blocks them, and **Decisions for later** names who owns each decision.
- Third-party and recurring costs are marked as needing a live quote rather
  than stated from memory.
- Any cost that falls outside your invoice but dominates the project is named
  and, where possible, measured.
- Sequencing encodes real dependencies, external deadlines are flagged, and
  independent items are identified as such.
- The unit and the currency are the ones this place uses.
- Every column sums, and money matches effort times the rate when there is one.
- Unverified arithmetic is resolved or explicitly held for manual review;
  the reply distinguishes script checks from manual checks.
- When the format carries a theme, it came from the project, or your reply says
  you chose it.
- Your reply names the judgement calls the user should check.
- Any external write has authorization for its content, destination, and
  audience. The reply states actual access and whether delivery occurred.
