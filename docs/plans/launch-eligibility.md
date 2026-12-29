# One module decides whether a task may launch

## Problem

[`references/plan.md`](../../skills/scoussens-skills/orchestrating-work/references/plan.md#eligibility) says `next`, `reserve` and `dispatch` apply the same launch rules, but the recorder's commands disagree. Each case below was reproduced on a throwaway run at `7024675`.

| Situation | `next` | `reserve` | `effect` |
| --- | --- | --- | --- |
| An escalation puts 3 of 4 workers above the lead | Lists every task as launchable | Refuses | `--check` authorizes the launch and reserves it |
| Nobody has observed the workers since entry | Refuses, `inventory` | Refuses | `--intend` accepts, then `--check` refuses. The intent blocks the task until the lead settles it |

`reserve` is right in both. The seat limit lives in `cmd_reserve`, so the other commands never apply it. `effect --intend` applies its own subset of the rules.

The cause is the shape of the code. `lifecycle.preflight` holds most rules, but each caller must first build the two dictionaries it reads, and `preflight` writes results back into one of them. Some rules stay in the callers. No test calls the rules directly: the 14 tests in `test_preflight.py` use the command line and take 54 seconds.

## Design

A new module, `scripts/eligibility.py`, answers one question: may this task start now? [`GLOSSARY.md`](../../GLOSSARY.md) defines the term.

```python
view = eligibility.read(run)                         # reads shared facts once
view.check("part0", stage="reserve")                 # a new worker: (refusal, terms)
view.check("part0", stage="reserve", handle="T-12")  # reuse a worker
view.sort()                                          # every task by what it waits on, for next
view.batch(["part0", "part1"])                       # which of these can start together
```

These properties matter more than the names:

- A view reads the shared facts once, including other runs' files. `next` asks it about every task and every reusable worker. `reserve`, `dispatch` and `effect` open a fresh view while holding the lock.
- A check returns a refusal or the terms to launch under, such as title, model, paths and brief. It changes nothing it was given.
- The first refusal wins, in today's order.

| Inside the module | Outside |
| --- | --- |
| Every rule in `preflight`, `launch_barrier` and `launch_slots` | Host facts: observations, reservations and grants stay in `lifecycle.py` |
| Building the snapshot and assignment | Ranking seats: `planning.check_seats` also serves `init` and `sync`, so the module calls it |
| The seat limit and the push and route rules | The owner's launch ceiling: `launch_policy.py` |
| `dispatch` rules about who may take a task: support work, the lead's own work and file changes on the lead's model | Checking the brief's text and writing the dispatch record |
| Sorting tasks into ready, waiting, held and exhausted, and picking the batch that fits together | Wording the lead's next steps |

## Work, in order

### Pull request 1: make the commands agree

The smallest fix in the current code. It changes behavior.

- The seat limit applies wherever a new reservation could be made: `next`, `reserve`, and `effect --intend` and `--check`. It is the last rule applied, as in `reserve` today. It holds the whole run and leaves existing reservations alone.
- `next` reports it under a new refusal kind, `seat-balance`, with one step for the lead: lower seats and sync. The step says that raising the lead's own model is the owner's decision. When work already reserved, running or finished breaks the limit alone, lowering seats cannot help, so `next` reports a gate for the owner instead.
- `effect --intend launch` applies every launch rule and records nothing when one fails. `--check` applies them again. Repeating an open intent still returns the first operation.
- `references/lifecycle.md` and `references/plan.md` describe the result.

### Pull request 2: move the decision into the module

No behavior changes. The fields of `next`, the refusal kinds, their wording and their order stay the same. Existing command-line tests pass without edits. New tests call the module on a real run in a temporary folder with a set clock. The old functions are deleted, not wrapped.

A separate last commit removes command-line tests that the new ones fully replace. It keeps the tests that `next` and `reserve` agree.

## Acceptance criteria

Pull request 1:

- [x] After an escalation puts most workers above the lead, `next.launchable` is empty, and `next`, `reserve`, `effect --intend` and `effect --check` give the same `seat-balance` refusal.
- [x] In that state `next` gives the lead exactly one step to clear it, `stop-check` says `continue`, and the lead can launch again after lowering seats and running `sync`.
- [x] When committed work alone breaks the limit, `next` names the owner as the one who can clear it and gives the lead no step that cannot work. Raising the lead's model and syncing reopens launches.
- [x] A worker reserved before the limit was crossed can still be prepared, sent its brief and recorded.
- [x] An `effect --intend launch` that fails any launch rule leaves `lifecycle.json` unchanged.
- [x] The agreement tests in `test_preflight.py` compare `effect` as well as `next` and `reserve` for every new reservation.

Pull request 2:

- [x] `run.py` and `lifecycle.py` hold no launch rule and build no input for one, with one exception. `dispatch` itself refuses a lead that records a seated assignment as its own work, because that refusal comes after its checks of `--model` and `--reason`. Moving it would change which refusal the lead sees first.
- [x] A check leaves its view unchanged: asking twice, or in another order, gives the same answers.
- [x] The existing evals pass unedited in the commit that moves the code.
- [x] Each refusal kind has a direct test in the new module's evals.

Both: `npm run verify` passes, and the skill's trials run where its instructions changed.

## How to verify

- `python3 -B -m unittest discover -s skills/scoussens-skills/orchestrating-work/evals`. The new regression tests must fail on the code before each fix.
- For pull request 2, run the same saved runs through `next` before and after the move, with the same clock, and compare the JSON. Any difference is a failure.
- `npm run verify`, then the trials in [`distribution/agent-evaluation.md`](../../distribution/agent-evaluation.md).

## Risks

- A lead that records a launch intent before observing its workers is now refused. One existing test did this in its setup and now observes first.
- The order of refusals is visible to running leads. The JSON comparison above guards it.
- A run in progress may already be over the seat limit. After upgrading, `next` stops offering launches there. `reserve` already refused them.

## Decisions

The owner agreed to all of these on 26 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| Refuse at `--intend`, and check again at `--check` | A light check at intent, which leaves an intent that blocks its own task |
| Rules about who may take a task move into the module | Leaving them in `dispatch`, which keeps launch rules in two places |
| The lead clears a seat-limit hold where lowering seats can | Waiting on the owner, although the lead can lower seats alone |
| Fix first, then restructure | One pull request, which delays the fix and mixes behavior with structure |
| A new file named for the glossary term | Growing `lifecycle.py`, already 1,418 lines |
| One view, many checks | A standalone function, which rereads other runs' files for every question |
| The module sorts tasks for `next` | Leaving it there, which exposes the raw facts and repeats the rules |
| Test the module directly, then trim | Only command-line tests, which are slow and hard to aim at one rule |

Two existing rules stand: the seat limit holds the whole run, and existing reservations continue. [ADR 0001](../adr/0001-persistent-goals.md) and [ADR 0004](../adr/0004-explicit-backup-seats.md) still apply: no lifetime launch quota, and a seat without a usable backup waits.
