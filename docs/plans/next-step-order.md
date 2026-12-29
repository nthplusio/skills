# The lead gets one next step, whichever list it reads

## Problem

`next` returns the lead's work twice. `actions` carries an ID and a short instruction, and `doNow` carries exact commands. Two pieces of code word and order them separately. The skill says to follow the first item of `actions`, while `stop-check` answers from `actions` and then points at `doNow`.

Recording every `next` result from about half the recorder's test files gave roughly 1,430 distinct states with work left:

- In 503, the two lists started with different steps.
- In 138, a worker nobody had inspected was in `actions` and missing from `doNow`.

The second case takes two commands to reach. Start a task and dispatch it where the report route is unconfirmed. `stop-check` refuses to end the turn until the lead inspects the worker, and `doNow` never mentions it.

## Design

Each step is written once, where `coordination.evaluate` creates its action. `Run.steps` supplies the wording that needs the run's own records, such as a branch or a suggested model. `coordination.rank` sets the order, and `stop-check` and the report read the same text.

`Run.do_now` prints the actions' steps in order. Reminders, waits and advice belong to no action, so they follow. An action with no text of its own cannot exist, so no step can go missing.

## Acceptance criteria

First pull request:

- [x] Every action has a step in `doNow`, in the order of `actions`. The closing report keeps its own settled step.
- [x] Observing the workers comes before settling a reserved task.
- [x] Reminders and waits come after the steps.

Second pull request:

- [x] Each step has one text, using the fuller `doNow` wording, so `stop-check` gives the exact command itself.
- [x] A step about a task or worker names it, instead of saying only "Inspect it" or "Do it now".
- [ ] The skill's agent trials pass on the new wording before the owner is asked to merge.

## How to verify

`npm run verify`. The tests named for each criterion in `orchestrating-work/evals` must fail on the old code. Recording `next` across the recorder's tests again must find no action without a step.

## Decisions

The owner agreed to all of these on 27 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| `actions` sets the order for both lists | Order from `doNow`, which the skill does not tell the lead to follow first |
| Observe the workers before settling a reserved task | Settle first, on host facts that may be out of date |
| One text per step, the fuller one | Keep a short and a long text, which can disagree |
| Two pull requests, order first and wording second | One, where a wording change that agents misread would hold back the fix |
