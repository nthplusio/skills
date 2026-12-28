# Estimating from the code

How to turn a scope list into effort you can defend when someone asks where a
number came from. "Hours" stands for whichever unit the place prices in. For a
fixed price, estimate the effort the same way and keep it out of the document.

## Contents

- [Calibrate to the team, not to the industry](#calibrate-to-the-team-not-to-the-industry)
- [Read before you size](#read-before-you-size)
- [What the code tells you that the ticket does not](#what-the-code-tells-you-that-the-ticket-does-not)
- [Ranges, and what the two ends mean](#ranges-and-what-the-two-ends-mean)
- [Points and hours are different currencies](#points-and-hours-are-different-currencies)
- [Items you cannot price yet](#items-you-cannot-price-yet)
- [Measuring the cost that is not yours](#measuring-the-cost-that-is-not-yours)

## Calibrate to the team, not to the industry

Estimating guides encode a delivery model. When the team's differs, because of
its tools, its seniority, or how well it knows the system, every number
inherited from those guides is wrong by that multiple.

You cannot see the multiplier in the code. Find an anchor where the place keeps
its actuals, or ask for one: a recent item, what it involved, and what it took. Size everything
relative to that, and if the user later corrects the scale, rescale
proportionally rather than re-deriving.

When you know why the hours look the way they do, say it in one sentence under
the cost table. A reader who sees nine hours for work described as touching four
layers will assume you misunderstood the scope unless a sentence explains it.
State the delivery model plainly, without naming tools, and say whether the
saving is passed on or kept.

## Read before you size

For each item, open the code. The questions worth answering are always the
same three:

1. **What already exists?** Models, columns, service methods, routes, screens.
2. **What is missing?** The specific thing that has to be built.
3. **What else moves if this changes?** Callers, renderers, exports, tests,
   cached artefacts.

Question three is where estimates go wrong. A content-model change propagates
into every renderer; a new field propagates into every form that writes the
record. Count those surfaces before writing a number.

Useful opening moves, in the names and patterns the project's own language and
framework use:

```bash
rg -n '<Entity>' <where the data is defined>
rg -l '<how this code reads or writes the entity>' <place> --glob '!**/*test*'
rg -c '<how this code declares a screen or endpoint>' <place>
```

Counting the call sites of the thing you intend to change is the single most
predictive number available, and it takes one command. A change behind five
call sites and a change behind fifty are not the same change.

## What the code tells you that the ticket does not

Patterns worth naming when you find them, because each one explains a number
that would otherwise look arbitrary. The one behind the largest or most
surprising line goes under the cost table in a sentence. The rest go in the
document for the technical reader.

**Dead scaffolding.** A column, enum, or flag that exists and nothing reads.
Grep for it excluding generated code. If nothing consults it, the item is
building a mechanism, not extending one — but the schema work is already done,
which usually makes it cheaper than it sounds, not dearer.

**The half-built path.** Schema, service, and validation present; one link
missing. Common where a feature was specced then deprioritised. These are the
cheapest items on any list and the most satisfying to report.

**The absent seam.** The ticket asks for something the model has nowhere to
put — prose in a structure that only holds questions, a link in a field that
only holds a string. This is the expensive shape, because it means a schema
change plus every reader of that schema. Say so explicitly; it is the main
reason a cheap-sounding item is not cheap.

**The shared surface.** Several items landing in the same file or component.
Worth pairing them in the sequencing so the surface is touched once. Name the
pairing under the stage table — it reads as competence and it is true.

## Ranges, and what the two ends mean

Give every item a range, and define the ends once so the reader can interpret
all of them:

> The low end assumes the open questions on each item resolve cleanly, the high
> end assumes they do not.

That is honest and it is checkable. Avoid padding a single number to feel safe:
a padded point estimate loses the information a range carries, and a client
comparing two proposals reads the padding as the price.

Keep the ratio between the ends proportional to what you actually do not know.
A well-understood item is a narrow range. An item with an unresolved
architectural fork inside it is a wide one — or belongs under **Not priced
yet** instead.

## Points and hours are different currencies

Where the tracker carries story points, leave them alone when hours change.
Points measure complexity; hours measure delivery. A team that gets faster does
not make its past work more complex, and rescaling points to match a new pace
destroys every historical comparison the tracker holds.

If a ticket body carries an old hour figure that now contradicts the proposal,
report the discrepancy in the draft with the ticket reference and proposed
correction. Drafting a proposal does not authorize tracker edits. Change the
ticket only when the user authorizes that correction; preserve unrelated edits
and explain the revised estimate in the authorized update.

## Items you cannot price yet

An item belongs under **Not priced yet** in the cost section when a decision
that is not yours would change the number by more than the range would cover.
Two common shapes:

- **The client owes an answer.** Logistics, policy, which of three behaviours
  they want. Write the specific questions down; usually there are fewer than
  five and they take one call.
- **The item is really several projects.** "Translations", "reporting",
  "mobile" often hide two or three efforts with different owners and wildly
  different costs. Split it on the page, cost the parts separately, and
  recommend a first slice.

For both, give an indicative range and mark it indicative. The point is to show
the client the shape of the commitment without pretending to a precision you
do not have.

## Measuring the cost that is not yours

When an item depends on work the client performs — content, translation,
cleanup, review — measure the volume rather than describing it. The measurement
is usually a short script and it frequently changes the recommendation.

Count the real unit: words of prose in a corpus, rows needing review, screens
to redesign. Exclude what does not need the work — structural keys, generated
records, boilerplate — because including them inflates the number and the
inflation is the first thing a sceptical reader finds.

Then present the routes honestly, including the ones that reduce your own
invoice. Where automation can do a first pass cheaply, say so and price the
human review separately, because review is usually the real constraint. A
recommendation to do a small slice first, prove it, and decide from there is
almost always the right one when the total is large.
