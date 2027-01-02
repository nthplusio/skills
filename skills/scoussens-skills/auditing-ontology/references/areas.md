# The eight areas

Each heading's code span is the area's fixed ID. `scripts/findings.py` reads the IDs from this file, so add or rename an area here and nowhere else.

Each area gives the question, where to look, what makes a finding, what does not, and the usual smallest fix. Nothing here assumes a language, framework or store. Turn each description into search terms from the codebase you are in, and skip what it does not have.

## `identity`: one thing, one name

**Question.** When two parts of the system mean the same thing, can code prove it without guessing?

**Look at** references between records and the lookups that lack them, joins or lookups on a name, email, slug, URL or title, clients for outside systems and the ID they store, case folding, trimming or fuzzy matching near a lookup, hand-kept mapping objects, and "find or create" code. In documents, look at links whose target is gone, links by a name that two documents share, and one document kept in two places.

**Finding:** two places key the same thing differently and nothing maps them, a lookup uses a value that people can change, two mappings disagree, or readers who follow a link reach the wrong document or none. Cite both sides. For links, cite the link and a document it could mean, or two links whose target is gone.

**Not a finding:** an outside system's ID stored beside yours in one table. That is the fix, already in place. Different IDs for things that really are different, such as a user and that user's membership, are also correct. So are two documents with one name when every link gives the full path. One dead link is untidy, not a finding.

**Smallest fix.** Name one authority. Store its ID where the name was stored, or add one mapping table with a uniqueness constraint. For documents, link by full path, and keep one copy. Check new values against the authority when they arrive.

## `vocabulary`: one word, one meaning

**Question.** Does every reader of a value take it the way its writer meant it, and can a value that means nothing get in?

**Look at** status, kind, type, role, event and reason fields typed as plain strings, the same literals repeated across files, stored fields without a constraint behind a typed one, fallback branches that swallow unknown values, and free-form metadata that code later reads by key. Then look at meaning: units, signs, time zones, "set to" against "change by", a field whose name says one thing and holds another, and descriptions that people or agents act on, such as API docs, tool descriptions and form labels. Read each description against the code it describes.

**Finding:** a writer can produce a value that a reader does not handle, two lists of the same values have drifted, a description promises what the code does not do, or a reader depends on a field that nothing writes any more. Cite both sides. A test that fills in the field by hand hides the last kind.

**Not a finding:** a string that nothing branches on, or an outside provider's open-ended value kept as received beside a typed one.

**Smallest fix.** Correct the description, or name the unit in the field. For values, use one closed list, shared by writer and reader, with a check at the boundary and an explicit path for unknown values. Add a constraint in the store when more than one program writes the field.

## `model-output`: model answers treated as input

**Question.** What happens when the model returns something wrong but plausible?

**Look at** each model call and the first line that uses its result, such as a parse, a regular expression over prose, or a cast to a type. Follow the result to where it is stored or acted on. Check what happens on a refusal, a cut-off reply and an ID that does not exist.

**Finding:** output reaches a store, a person or an action without a schema check. Or the schema passes but names a thing that nobody looks up. Or the model decides something that a pattern, a lookup or an API already answers for certain.

**Not a finding:** prose that a person reads as prose, or a tool schema that the code validates again on receipt.

**Smallest fix.** Work in order from certain to uncertain: match patterns, look up the authority, call the API, and only then ask a model, with a fixed set of allowed answers. Validate the reply, look up every ID it names, and keep "unclear" as an allowed answer.

## `change-links`: from symptom to cause

**Question.** Starting from one thing that went wrong, how many hops to what caused it, and which hop needs a person's memory?

**Look first at** places where the code stops without saying why: a handler that drops the error, an error replaced by "failed", an early `return` that drops work, a retry that overwrites the last reason, and one end state such as "cancelled" that covers several causes.

**Then look at** log and error-tracker setup for a release or commit value, request or trace IDs and whether they survive a queue, a webhook or a scheduled job, deploy workflows for a record of what went out and when, and settings or feature flags that can change without a record of who and when. Look for an alert or incident that names the thing it is about by the same ID the code uses.

**Finding:** a named hop is broken. Say which one: outcome to reason, error to release, event to the job it caused, setting to the person who changed it, or alert to the thing.

**Not a finding:** a missing tracing product. One process with readable logs may need only a commit ID on each line. A link kept by the hosting platform counts as present, so mark the area unknown when you cannot see it.

**Smallest fix.** Store the reason beside the outcome, from a short fixed list. Log the kind of error and where it happened, and leave out message text when it could hold personal data. Put the commit on every log line and error. Pass one correlation ID through queues and webhooks. Write a row when a setting changes.

## `enrichment`: lookups that hold up the work

**Question.** When a helpful extra is slow or down, does the main job still finish?

**Look at** outside calls between receiving something and saving it, calls without a timeout, a group of parallel calls that mixes required and optional work, one error handler around the save and the extras, retries inside a request, and external calls inside a transaction.

**Finding:** the failure or delay of an optional step loses, blocks or duplicates required work. Show which step is optional and why.

**Not a finding:** a call the job cannot be correct without, such as a payment or a permission check. That call should block.

**Smallest fix.** Save first. Then enrich in a fixed order, with a timeout on each step, and record what is missing so a later pass can fill it.

## `provenance`: guesses stored as facts

**Question.** Looking at a stored value, can someone tell whether it was given, worked out or guessed?

**Look at** stored values filled by a model, a score, a match or a heuristic, and whether the record keeps the method, its version, the inputs and the time. Look at thresholds, weights and time windows: where they are defined, whether they agree with each other, and whether a test runs them on a known case. Look at code that overwrites a person's correction.

**Finding:** a later step treats a guess as a fact, a guess can replace what a person entered, or a rule fails on the example that its own comments or documents give.

**Not a finding:** a derived value that anyone can recompute from stored inputs, such as a total.

**Smallest fix.** Store how the value was made and what it was based on beside it. Keep a person's value in its own field, and let it win. Store a confidence number only when something reads it.

## `reasoning`: why, not only what

**Question.** The next time this breaks, will anyone find what was learned last time?

**Look at** incident notes, postmortems, decision records, fix commits and pull request text. Check whether they name the affected thing in the same words the code uses, and whether they say what was ruled out.

**Finding:** the repository shows repeated fixes to the same place with no recorded cause, or incident notes that nobody could find from the code or the alert.

**Not a finding:** no incident notes in a young project. When the reasoning may live in chat or a ticket tracker, the status is unknown, not finding.

**Smallest fix.** One short note per incident in a fixed shape: affected thing by ID, first sign, cause, evidence, what was ruled out, and the change that fixed it.

## `approval`: automation that changes things

**Question.** What can change a live system, its data or what its users see without a person agreeing, and can it be undone?

**Look at** jobs, agents, bots and model tool calls that write, send, delete, pay, merge or deploy. For each, find the check before it acts, the record after it acts, and the way back.

**Finding:** an action based on a guess has a real effect with no approval, no record or no way back. Say which of the three is missing.

**Not a finding:** a fixed rule that does what the owner set it to do, such as a nightly cleanup with a tested limit. Approval is for judgment, not for every cron job.

**Smallest fix.** Split propose from apply. Store the proposal with its evidence, let a person approve it, and record who did.
