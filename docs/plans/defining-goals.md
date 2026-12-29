# The owner approves the goal before a run starts

## Problem

`orchestrating-work` asked a new goal's owner how to run the work, never what the work was. The lead wrote the acceptance criteria itself and the recorder froze them unseen. In one real run, the owner's first product answer after the freeze described a different core feature that none of the seven frozen criteria covered, while a worker was already designing the lead's version. In an earlier run, one fix went through six versions without a merge: nobody had a real example of the fault, no pass condition was agreed, and nothing said when to stop.

## Acceptance criteria

- [x] `defining-goals` researches, plays the goal back alone, interviews in rounds and ends with one page the owner approves.
- [x] The page marks every criterion as said, agreed or assumed, and names missing inputs with what they leave unproven.
- [x] An approval covers only the wording that was shown. Any edit needs a new one.
- [x] `run.py init` refuses a new goal without a current approval, and a plan whose goal, criteria or open topics differ from it.
- [x] On Amp and in Claude Code, `init` finds the owner's own message itself. A relay, an earlier message, another person or a yes with a condition starts nothing.
- [x] The approved exclusions reach every worker brief, and `next` repeats the exclusions and stop rules to the lead.

## How to verify

- `python3 -B -m unittest discover -s skills/scoussens-skills/defining-goals/evals`
- `python3 -B -m unittest test_goal_gate` in `skills/scoussens-skills/orchestrating-work/evals`
- `python3 scripts/trial.py prepare --out /tmp/trial --skill defining-goals --baseline none`, then follow `distribution/agent-evaluation.md`. The first case replays the shape of the run above.

## Decisions

- The owner chose a hard gate over a reminder. No flag skips it, and "use the defaults" answers only the setup questions.
- The approval is a fixed line with a code taken from the goal's content. A plain "yes" cannot show which version it answers.
- Where the recorder cannot read the lead's conversation, it accepts the approval recorded in the goal file and reports `verifiedBy: null`, as it does for other owner messages it cannot authenticate.
- A continuation of an open goal needs no new approval, because `init` already requires the same criteria. A second-level lead works inside an approved goal.
- The interview stops when every answer left would only correct a line on the page, not when every design question is settled. In a trial, an earlier wording that asked about anything able to change a check produced five trivial questions for a request that was already clear. Its answers live in the goal file, not the decision ledger.
- `defining-goals` owns `scripts/goal.py`. `orchestrating-work` carries a copy, and a test fails when they differ.
