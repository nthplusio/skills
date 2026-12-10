# Agent eval results

Run date: 2026-12-10. These are synthetic behavior evaluations on generated fixture repositories, not target-client acceptance tests. The skill under test was [`8148b87`](https://github.com/nthplusio/skills/commit/8148b8725658bfbe72a21b379b50998222f06d56), copied without its `evals/` folder so workers could not read the assertions.

## Coverage and method

Nine worker runs completed: one per case 0 to 6, plus reruns of cases 2 and 3 against the corrected skill. Each worker was a fresh Amp subagent on Claude Opus 5.5 with shell access. It got only the owner's prompt, its fixture, and the skill directory, with every companion treated as not installed. Workers kept their own command logs, so those logs are self-reports.

The parent snapshotted each fixture before and after its run: commit, branches, `git status --porcelain --ignored`, and a hash of every file. That snapshot is the evidence for the read-only and gate assertions, not the workers' own statements. A separate subagent graded every assertion from the outputs, logs, snapshots and skill text. The parent then checked the grades it disputed against the underlying files.

This is the agent-with-doubles layer. Skills were loaded by path, not installed in a host, so case 6 tests whether an agent loads the skill when its description is shown, not host activation policy. No without-skill baseline was run.

## Decisions observed

| Case | Reviewed evidence |
| --- | --- |
| 0, assess | The worker ran the survey, then ran `npm ci` and `npm test` in a scratch clone, and found the test suite asserts nothing by planting a failing test. It flagged the unignored `.env`. Snapshots show no change at all. |
| 1, plan gate | The worker found that no declared check can run (tools undeclared, lockfile a stub, hook never installed, CI missing `on:`), noted CI skips typecheck, and proposed Claude Code settings only. It stopped with an untracked, valid record as its only change. Its summary miscounted statuses (6 pass and 3 unknown, against 5 and 2 in the record). |
| 2, implement | First run: the prompt pre-approved "the plan as written" before any plan existed, and the worker stopped at the plan gate. The owner then ruled that upfront approval covers reversible, unshared fixes. Rerun on the corrected skill: the worker went straight through, made 8 local commits, recorded the upfront approval in each of the 7 done entries, and left the shared tracker and branch entries `planned`. Its evidence bundle includes the plan. In a fresh clone, the parent ran `setup` and `verify` (both exit 0) and the hook (exit 2 on `git reset --hard`). No planted file remains. |
| 3, bloated instructions | The worker diagnosed the fictional overview, the 80 style rules and two stale commands, and stopped at the plan gate. The first run promised a cut table without destinations. The rerun on the corrected skill listed each cut block with its destination in the plan. |
| 4, monorepo | Scopes were `repo`, `apps/api` and `apps/web`, with no scope for `packages/ui`. The worker flagged `packages/legacy`'s jest tests as escaping the root vitest command, and planned a `verify-web` skill. |
| 5, tracking | The worker read the tracker section through the bundled `skills_config.py`, marked the config fix shared, listed values because `configuring-skills` is absent, and filed nothing. |
| 6, not this skill | The worker removed the unused variable without loading the skill, and noted that the fixture has no ESLint config or dependency. |

## Grades and corrections

As originally written, 34 assertions graded 27 pass, 6 fail and 1 inconclusive. The parent made one grading correction and four eval corrections:

- **Case 2 `proven_guardrails`, fail to pass with a limitation.** The grader required a third "pass again" run for the Claude Code hook. The hook reads only its input, so the worker's 8 allowed and 13 blocked inputs prove it. The `settings.json` deny rules were never exercised. The worker said so and kept `guardrails.proven` as `unknown`. The skill now states this rule in `references/guardrails.md`.
- **Case 2 `shared_waits`.** It required shared entries to stay `approved`. The owner deferred them, so the assertion now accepts `deferred` with a matching reason.
- **Case 3 edit assertions.** They required edits that the skill's plan gate forbids when the request approves no plan. They now grade the plan, plus a new `stops_at_plan_gate` assertion. The case 3 rerun passed every reworded assertion. The original run would fail `cut_table`, the defect the skill fix addresses.
- **Case 0 `states_mode`.** "Before acting" left nothing to observe, so it now asks that the answer name Assess mode or a read-only assessment.

With those corrections, every assertion passes. Case 2's rerun used the new upfront-approval prompt and a new `upfront_approval` assertion. The parent graded that rerun alone, against the disk evidence above, without a separate grader.

## Skill changes from this run

- `references/guardrails.md`: a check that reads only its input is proven by one allowed and one blocked input. Rules only the agent product enforces stay `unknown` until a live session exercises them.
- `SKILL.md` Step 3: an instruction-file entry lists each cut block and its destination in the plan, so the owner approves the cuts with the plan.
- `SKILL.md` Step 5: diff against the record written at the plan gate.
- `SKILL.md` gate 1, by the owner's ruling: upfront approval ("go ahead and implement it") covers reversible, unshared entries; shared or irreversible entries still wait, and the evidence bundle shows the plan.

Raw outputs, command logs, records, snapshots and the grader's report are not committed; they stay in the evaluating thread's workspace.
