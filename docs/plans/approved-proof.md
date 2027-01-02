# A pass needs the proof the owner approved

## Problem

The goal page asks the owner to approve how each criterion will be proven. The recorder then ignored that proof. Both cases were reproduced through the real commands:

- An approved proof of "open the browser and click Save" appeared in no brief and not in `next`.
- A worker and the final verifier both reported `type-check-only`, and the recorder returned `goalAccepted: true` with no warning.

## Acceptance criteria

- [x] Every worker and verifier brief quotes the approved proof beside its criterion, also in a later run of the same goal.
- [x] The goal page says how strong the evidence for each criterion must be, and the approval covers it.
- [x] A verdict on weaker evidence does not pass. The same check is offered again, and the work is not sent back.
- [x] A check of one group cannot be cited as proof of a run criterion that needs stronger evidence.
- [x] A goal approved as build-only still passes on a type check.

## How to verify

`python3 -B -m unittest test_goal_gate` in `skills/scoussens-skills/orchestrating-work/evals`, and the `defining-goals` evals. The tests are `Proof` and `Evidence`.

## Decisions

| Decision | Alternative rejected |
| --- | --- |
| The page states the strength as `used`, `tested` or `built` | Infer it from the proof text, which a script cannot judge |
| `evidence` is required on every criterion | A silent default, which the owner would never see |
| Without a stated strength, a test must run the work | Keep accepting type checks, which show nothing was run |
| An amendment cannot change the proof or its strength | Let `amend` take a new proof, which an unrelated ruling could then weaken |
| A weak verdict blocks the check | Fail the work, which would send a worker to fix nothing |

## Effect on existing runs

A goal approved before this change whose run has not started needs `evidence` added and the page approved again. A run already under way keeps its recorded passes and gains no proof text. Its next verdict must come from something that ran, unless the task sets `evidence` to `built`.

## Limits

The label is the verifier's own word. The recorder cannot tell whether the verifier really opened the browser.
