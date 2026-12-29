---
name: defining-goals
description: >-
  Turns a request into a goal the owner approves before work starts. Researches the facts, plays the goal back as a story, interviews in short rounds, looks for ways the checks could pass and still disappoint, then shows one page with every assumption marked. Use when asked to define, set or scope a goal, pin down requirements or acceptance criteria, or agree what done means, and before orchestrating-work starts a run on a new goal. Not for choosing how a run is staffed, breaking an agreed goal into tasks, or a single decision inside work already under way.
compatibility: Python 3.9+ for scripts/goal.py (standard library only).
metadata:
  needs: helpers.invoke, artifacts
---

# Defining goals

A run delivers what its checks say. When the lead writes those checks alone, the owner finds the misunderstanding after the work. Find it first: end with a goal the owner has read and approved, in which they can see what you guessed.

Start no worker, plan or product change until the approval is recorded. Reading and small throwaway measurements are fine. A small or fully specified change still waits, and so does a session where nobody can answer now: end with the page, and the owner replies when they return.

**When the request leaves only details open**, do step 1, then go straight to step 4. The owner's first message from you is then the page. The same goes when they tell you to skip the questions. No instruction to hurry replaces the approval.

**A question or an assumption?** When you would recommend one answer and the owner could correct it with one line on the page, write it there as an assumed check and do not ask. Whether an empty file prints `[]` is an assumption. Ask when a wrong guess would change what the product is, who it serves, where its content comes from or what proves it works.

## 1. Look up the facts

Read the code, tickets, meeting notes, earlier rulings and documents the request touches. Give wide reading to a helper. Never ask the owner for something you could look up.

List what the request could mean. For each noun in it, ask where the thing comes from, who makes it and what it is used for. “A template library” could hold templates you write, templates users save, or outside documents the product converts. Those are three different products.

## 2. Play the goal back as a story

Send one message about the goal alone. A request to correct you gets no answer when it shares a message with other questions.

- Tell what one kind of person does with the finished result, from start to end, in three to five sentences.
- Then give one to three other readings that would lead you to build something different. A reading that changes only a detail is not one.
- Ask which is right, what is missing, and for one real example: a file, a link, a screenshot or a case that went wrong.

End your turn and wait. Skip this step only when the request rules out every other reading.

## 3. Interview in rounds

Settle each of these. The request, step 1 or the reply will already answer many, and a safe guess settles the small ones.

- **Who** uses the result, and at what moment.
- **Source** of every input and piece of content, and the right to use it.
- **Real example** the result must handle, and whether you hold it.
- **Quality bar**: what separates good enough from not.
- **Proof**: what the owner would try, to believe it works.
- **Out of scope**: the nearest thing someone might expect and not get.
- **Finish**: merged, on a test build, live, or in someone's hands.
- **Stop rule**: the result or number of failed approaches that brings the work back to the owner.

Ask in rounds. A round holds every question worth asking that does not depend on another open one, up to five. Number them Q1, Q2 and so on without restarting, so a reply can never answer a decision (D) or setup (S) question:

```
**Q3. Is a converted drawing only a layout guide, not accurate enough to drill from?**
Recommended: yes. Drilling accuracy needs a scale on every drawing, and two of the three samples have none.
```

Word each question so that “yes” accepts the recommendation. Drop or reword later questions as answers arrive. Treat an answer that describes something new as a new reading: go back to step 1 for it, and say how the story changed.

**Stop when every plausible answer left would only correct a line on the page.** Write those as assumed checks. Leave a choice to the work, as an `open` topic, only when no answer to it would change a check. If an answer would change what gets built, ask it now, however much it looks like a design question.

An interview answer needs no entry in the decision ledger; the goal file holds it. Use `decision-needed` for a choice that later work outside this goal must follow.

**When nobody can know yet**, such as whether a method works at all, define a smaller goal first: set `kind` to `discovery`, with its own checks and stop rule. Its result supplies the full goal, which needs its own approval.

## 4. Write the goal file

Save it as `.orchestrate/<slug>/goal.json` in the authorized workspace, where a run of the same slug will look. Start from `python3 -B <this skill>/scripts/goal.py template`.

- `request`: the owner's own words, whole, and `where` the message is.
- `criteria`: one observable result each in `text`, and in `proof` how someone will check it. `basis` is `said` for the owner's words, `agreed` for a recommendation they accepted, `assumed` for everything else. The first two need a `source` that quotes them. Silence is not agreement.
- `evidence`, in each criterion: the weakest proof the owner should accept. `used` means someone uses the real result, or reads a finished document against its sources. `tested` means an automated test runs it. `built` means it only builds or type-checks. Choose `used` for anything a person will see or do. `orchestrating-work` refuses a pass on weaker evidence.
- `inputs`: what the work or its proof depends on. For one you do not hold, say in `without` what cannot be proven. When it is the only proof of a check, ask for it, define a discovery goal to get it, or drop the check. A stand-in you made cannot prove the real case.
- `stopRules`: conditions someone could observe, such as “two approaches both fail on the sample drawings”.
- `open`: each topic left to the work, and in `harmless` why no answer to it would change a check. If you cannot write that sentence, go back to step 3.

## 5. Try to break it

Give a fresh helper the goal file and nothing else of the conversation. Ask it for up to three results that would pass every check and still disappoint the owner, each with the check that lets it through, and any check two people would judge differently. Do this yourself when the goal has one or two obvious checks or no helper is available.

Tighten a check to close each real gap. When closing it needs the owner's preference, ask one more round.

## 6. Get the approval

1. Run `python3 -B <this skill>/scripts/goal.py page <file>`. The script is in this skill's folder, not the project. It refuses an unfinished goal and names what is missing. Never write the page by hand: only the script's page carries the code an approval needs.
2. Send what it prints, unchanged, with nothing else in the message to answer. The approval is not a decision card, and questions about how to run the work come after it. Where the harness has reply buttons, offer the approval line as one, as plain text. For a long goal, publish the page as an artifact too. End your turn.
3. When the reply is that line alone, run `goal.py approve <file> --words "<their whole reply>" --where <link to it>`. Any other reply is a change or a question. A yes with a condition is a change: edit the file, run `page` and ask again, saying first what changed.

The code in the line comes from the goal's content, so an edit after the page is shown needs a new approval. `goal.py check` shows the state without starting a new showing.

## 7. Hand it over

`approve` prints the goal, `acceptanceCriteria` and `decisionAreas`. Copy all three into the plan unchanged. In `orchestrating-work`, send the setup questions next; its recorder refuses a new goal whose plan differs from the approved file. Outside a run, work from the goal file and check the result against each `proof`.

## When the goal changes during the work

An approved goal is not edited in place. When the owner says something no check covers, or that contradicts one:

1. Hold the tasks it touches and tell their running workers now. Others go on.
2. Play the changed story back and ask only what the change opens up.
3. In a run, amend the checks through `orchestrating-work`'s ruling and correction steps. A different product is a new goal with its own page.

## Done when

The owner's own message approves the page as shown, every check has a proof, every guess was marked as one, and no topic left open could change a check.
