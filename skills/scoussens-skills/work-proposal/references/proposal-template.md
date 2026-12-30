# Plan and proposal template

Use this for every client plan or proposal, with two exceptions. When the client
requires its own structure, as many RFPs and contracts do, keep the client's
headings. When the place's `template` setting names a file, keep that file's
headings. Apply the rules here inside either one.

## Contents

- [Rules](#rules)
- [The document](#the-document)
- [How to fill each section](#how-to-fill-each-section)
- [The cover email](#the-cover-email)
- [Where the format comes from](#where-the-format-comes-from)

## Rules

- The body is about two pages, or 700 words with its tables. It asks the reader
  for one decision, and that decision comes first.
- What changed, what was tested, and what was found go in an appendix of one
  page, not in the body. The one exception is a finding that changes the
  decision, the cost, or a top risk, which gets one line in the body.
- Engineering detail goes in a separate document for the technical reader.
- Say what isn't known or priced. Every figure traces to a source.
- Leave out how the work was done, such as tools, revision numbers, and
  internal names. When the hours look low for the scope, one sentence under the
  cost table can say why.

Use "I" or "we" throughout, whichever fits the sender, and match the headings
to it. Keep the sections in the order shown. Drop a section or a line that has
nothing to say, except **What it costs** and **Not included**, which always
state where they stand.

## The document

Copy this block, then replace every `<…>` marker. When a fact is missing, such
as the client's name or the date, leave a visible `[client name]` in its place
and list what is missing in your reply. Do not invent it.

```markdown
# <Project>: <plan or proposal>

<Client>, <date>. Prepared by <name>.

## What I need from you

<The one decision, worded so that the reader can answer yes or no. When the document is priced, include the total.>

- **A yes starts:** <the first stage, and when>
- **Your users notice:** <what changes for them, or that nothing does>

## The problem

<One sentence, in the reader's terms.>

- <Up to three bullets, each something the reader has seen or paid for. Drop them when you have no evidence.>

## What you get

- <A result the reader can see, not a feature. One line each.>

## How we get there

| Stage | What happens | Done when |
| --- | --- | --- |
| <Stage> | <One sentence> | <A result that someone can check> |

<What stays off until an earlier stage passes. Which stages stand alone and can be approved separately. Any external deadline, and the stage it binds. Who confirms that a stage is done.>

## What it costs

<Whether build effort and price are included. When they are, the agreement that sets the price, and what the low and high ends mean.>

| Item | <Hours or Days> | Cost |
| --- | --- | --- |
| <Stage> | <low–high> | <low–high, with the currency> |
| Total | <low–high> | <low–high, with the currency> |

<One sentence on why the largest line costs what it does, when the research shows it.>

- **Stays the same:** <costs that this work does not change>
- **Added:** <recurring or outside costs that have a figure. Label an upper estimate as one.>
- **From your team:** <the access, information, and person the work waits on, and by which stage. The time it takes, measured.>
- **After it's live:** <who runs it, whose accounts it's in, and how faults and later work are charged>
- **Not priced yet:** <any cost without a figure, what blocks it, who decides, and an indicative range if there is one>
- **Possible savings:** <what could go down, and when that is known>

## What could go wrong

| Risk | What we do about it |
| --- | --- |
| <The top three only> | <The action, not a reassurance> |

## Not included

- <Something that the reader might assume is covered>

<How an addition is handled, such as "Anything you add later gets its own price and waits for your yes.">

## Decisions for later

| Decision | Who | What I recommend | Before |
| --- | --- | --- | --- |
| <Decision> | <Person or role> | <Recommendation> | <Stage> |

## Appendix: background

- **What changed since the last version:** <the changes that matter to this reader>
- **What we tested:** <the test and its result>
- **What we found:** <findings outside the scope, stated plainly>
- **What still stands:** <what earlier versions said that is unchanged>
- **What we haven't tested:** <the gaps>
```

## How to fill each section

**What I need from you.** One decision, not a list. When the work needs several,
ask for the one that starts it and move the rest to **Decisions for later**.

**What you get.** Promise a saving in time or money only when the current figure
was measured, and count the checking and rework that stay. When someone supplies
an unmeasured figure, leave it out, say what people can now do instead of what
they save, and say in your reply that you left it out.

**How we get there.** Number the stages only where the order is real. When one
stage comes first and the rest are independent, say that under the table instead
of numbering them. "Done when" names a check, such as "a test order reaches the
shop within a minute", not "ordering works". When an unusual case is where the
cost or the risk is, the check covers that case. Name one person or role who
confirms the checks, under the table rather than in a column. "You" is not a
role when more than one person reads the proposal.

**What it costs.** Match the rows to the stages, so that the reader can see what
each yes buys. Keep the table to about eight rows. When the reader needs more,
such as a procurement team that compares line items, put subtotals here and
attach the full price schedule. Price in the unit and currency that the
agreement uses. For a fixed price, drop the effort column. For an unpriced plan,
delete the table and say that build effort and price are not included. Write
recurring costs as bullets, not as a second money table, so that
`scripts/check-totals.py` can match every money column to effort.

Name each cost once. An item whose hours hold whatever the client decides stays
in the table, even when it can't start until they decide. Only the part that the
decision changes goes under **Not priced yet**.

**From your team** names only what a stage can't start without. Leave out what you
already have. **After it's live** is part of what a yes commits the reader to, so
it states what the agreement says about faults, upkeep, and accounts. When the
agreement is silent, write "not agreed yet" and give the question a row in
**Decisions for later**, with a recommendation. Never invent a free repair
period or a support price.

A client can hold the sender to every sentence that says "we will". Keep each one
that a stage needs, and list in your reply the ones that neither the user nor the
agreement gave you.

**Not included.** End with one sentence on additions. When the agreement has a
rule for changes, state that rule. The sentence in the block is the default when
it has none.

When these lines push the body past its limit, first cut **Possible savings** or
**Stays the same** where it says little.

**Decisions for later.** Each item under **Not priced yet** that waits on a
decision has a row here that names who decides.

**Appendix.** Start it on its own page. When a finding earns a line in the body,
the appendix keeps the detail. A fault that is costing the client money or data
today counts as a top risk, even when its fix is outside the scope. A first
version has no "what changed" line.

## The cover email

Keep it to about 100 words.

```markdown
To: <the reader who decides>
Cc: <other readers>
Subject: <Project>: <the decision, in a few words>

Hi <name>,

Attached is the <plan or proposal> for <project>. It is <two> pages, plus a one-page appendix.

I need one decision from you: <the decision>.

The cost to know about is <the one that the total leaves out, or the total when nothing is left out>.

<Other reader>: <the one part that concerns them.>

<Signature>
```

Write one line for each other reader, and drop the line when there is none.
Drafting the email does not authorize sending it.

## Where the format comes from

The format combines a one-page project charter with a short consulting proposal:

- [Project Charter: The Foundation of a Strong Project](https://bpmoportal.berkeley.edu/best-practices/project-charter-foundation-strong-project)
- [How to Write a Short, Effective Proposal](https://alanweiss.com/resources/hot-tips/how-to-write-a-short-effective-proposal/)

No single template is proven for every kind of work, so treat the section list
as a default, not as a standard.
