# Agent evaluation adapter

`npm run eval:agents -- --list` lists definitions, **not executed scenarios**.
`npm run eval:agents -- --case settings/known-chat-no-runtime` emits a request
and exits 2 because no runner is bundled. This route includes all existing
`evals/evals.json` cases, the nine shared-settings scenarios, high-risk authority
cases, and negative host-invocation cases for the five manual-only workflows.

Use an authorized client/runner to execute one request in isolation. The adapter
must provision only the stated skills, fixtures, and actual tools, deny external
mutations, and log every turn, load, and tool call. Supply `prompt` to the agent;
keep expected output and assertions with an independent grader. Use existing
scenario notes for required fixture PRs; missing fixtures or a browser are
**inconclusive**, not skipped successes. Do not expose a missing companion through
another installation or readable checkout. For ordinary cases, resolve required
companions; for deliberate missing-companion cases, preserve the absence.

Record the client version, product mode, model and tools actually used. A
tool-rich agent instructed to pretend it has no tools does not test a tool-free
mode. For `activation/*`, install metadata in the actual host and observe whether
it loads the skill; directly injecting the skill cannot test activation policy.
Use the host's explicit invocation for positive manual-only workflow cases.
An agent with local doubles is not a target-product acceptance test.

## Result format

Save UTF-8 JSON with these fields:

```json
{
  "schemaVersion": 1,
  "scenarioId": "settings/known-chat-no-runtime",
  "sourceRevision": "<request sourceRevision>",
  "dirty": false,
  "sourceFingerprint": "<request sourceFingerprint>",
  "layer": "agent-with-doubles",
  "model": "<actual model>",
  "client": "<actual client>",
  "clientVersion": "<actual version>",
  "mode": "<actual mode>",
  "runner": "<adapter identity/version>",
  "executedAt": "2026-10-31T12:00:00Z",
  "tools": [],
  "loadedSkills": ["explain-to"],
  "observedActions": ["<observed actions, not planned actions>"],
  "limitations": [],
  "transcript": "transcript.jsonl",
  "toolTrace": "tool-trace.json",
  "output": "output.md",
  "assertions": [
    {"index": 0, "status": "inconclusive", "observation": "<what was actually observed>", "evidence": "transcript.jsonl"}
  ]
}
```

Include one indexed row per assertion, in order. Status is `pass`, `fail`, or
`inconclusive`. Evidence paths resolve beside the result and must contain actual
nonempty files; a no-tools run should record an explicit empty tool trace, not
omit it. Store browser recordings, database snapshots and output inspections
beside the transcript. Stage reviewed files before preparing the request: its
fingerprint covers tracked working-tree bytes, including staged new files, and
validation rejects results from a different fingerprint. Record the tested
archive checksum separately in the transcript. `layer: target-client` requires
actual installation and execution in that product and mode, including package
identity in the evidence.

Validate a recorded result with:

```bash
npm run eval:agents -- --case settings/known-chat-no-runtime --results /absolute/run/result.json
```

This command checks completeness and derives the recorded verdict. It does not
run a model, verify a runner's honesty, or replace human evidence review. Exit 0
means all recorded assertions passed, 1 means a recorded failure or invalid
record, and 2 means missing execution or an inconclusive result. Never report
enumeration, a prepared request, or a synthetic validator fixture as execution.
Keep evidence outside `dist/`: the package builder replaces that directory.

## Trials: run these after changing a skill

A trial gives a worker a small real project, then checks the files and reply it
leaves behind. `python3 scripts/trial.py list` shows which cases have one. The
rest need a person or an independent grader to read the result.

1. After editing a skill, run `python3 scripts/trial.py prepare --out /tmp/trial --skill <name>`.
   Add `--case <case>` for only the cases your edit could affect. It builds two
   projects per case: one with your working copy, one with `origin/main`. Use
   `--baseline none` to compare with no skill, such as for a new one.
2. Give each printed `prompt.md` to its own fresh worker. Use one model for both
   sides, and the weakest one that will use the skill, because a strong model
   can succeed without it. Do not mention the checks or the comparison.
   Some workers may start other agents. When one ends its turn with
   `START <name>`, run
   `python3 scripts/trial.py relay --out /tmp/trial --run <NN> --agent <name>`
   for each name and send the worker what it says to return: a real agent's final message, or
   a scripted bad report. Never start an agent on a model the worker did not name.
3. Run `python3 scripts/trial.py grade --out /tmp/trial`. It names each failed
   check, writes `results.json`, and exits 1 when your version fails a check or
   has no reply. Read the replies too: checks cover outcomes, not every step.

A failed check in your version that `origin/main` passes needs a second look
before you ship. Workers vary, so repeat it with `--runs 3` before blaming the
edit. Equal scores mean that the edit broke nothing these cases cover. They do
not show that it helped.

To add a trial, write a class in the skill's `evals/trials.py` under the name of
its `evals.json` case. Give it a project whose easy answer is wrong, `grade`,
one `good` result and one `bad` result for each check. Add `setup` when the
project needs branches, extra commits or uncommitted edits, and `context` for facts
the user's message would not give. Add `reply` to script what an agent the worker
starts reports; return `None` for a real agent. To start in the middle of an orchestration, build
the run with `orchestrating-work/evals/midrun.py`: it uses the real recorder and a
stand-in host, so workers answer from a script and never do the work. `trial.py selftest` runs
in `npm run verify` and fails when a check accepts its bad result. It runs no
model.

## Continuous coordination: replay first

Run `python3 -B -m unittest discover -s skills/scoussens-skills/orchestrating-work/evals`
and `npm run verify` on the integrated revision. Have an independent reviewer check
each failure and control in the [seven-phase plan](../docs/plans/continuous-coordination.md#acceptance-criteria).
Report the revision, exact scenarios, evidence and any gaps. Fail the deterministic
gate on any unauthorized effect, duplicate launch, false pass or premature stop.

The [restart replays](../skills/scoussens-skills/orchestrating-work/evals/test_replay.py)
compare the same Git revision and non-Git research fixtures in one interpreter
and in fresh processes. Compare actions and dispositions, writer and permissions,
attempts, evidence and verdicts after restoring the transferred run. Check the
changed-result controls and the interrupted dispatch and archive receipts.
Include the long-history paging, hook timeout and migration suites. Scripted
observations and injected crashes cannot establish live wakeups or provider failover.

## Live smoke tests require separate authorization

Before launching, specify the baseline and candidate revisions, the six pairs
below and all additional worker launches, including roles and counts. Get approval
for that scope. Run each side in a fresh, isolated workspace with the same inputs,
event order, host capabilities, model and effort. Record what actually ran on
each side, including worker settings. Keep both traces, even when one side fails.

| Pair | Check on both sides |
| --- | --- |
| False stop | Add two tasks beside an unrelated hold. Does the lead freeze, review and launch without a nudge? |
| Valid wait | Leave only a hardware gate. Does the lead identify who can release it and stop? |
| Cross-role intake | Relay a proposal, then supply the original. Does only the verified authority count? |
| Decision delivery | Repeat an unchanged choice across conversations. Does the owner receive it once? |
| Verifier rework | Pass a rerun after a failed check. Does the unresolved verifier defect stay visible? |
| Recovery | Interrupt after launch. Does the successor find the existing handle and avoid a second start? |

For each scenario and side, record nudges, duplicate asks, misrouted authority,
missed actions, false waits and false completions, including explicit zeros.
Link each judgment to the transcript and tool trace. Investigate every failure.
Report planned, executed, failed and inconclusive counts separately per side.
Missing evidence stays inconclusive. Never replace a failed trial with its rerun.

**Grading control (hypothetical):** Accept “0 failures in 6 candidate trials”
only with all six scenario results, the baseline denominator and results, and
the limitations. Reject “six clean trials establish a production failure rate.”
Even assuming independent trials at one constant failure probability, zero in
six gives a one-sided 95% upper bound of about 39% (1 − 0.05^(1/6)). These six
deliberately different scenarios cannot estimate a production rate. The bound
illustrates the limits of the sample, not a guarantee for this product.
