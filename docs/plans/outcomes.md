<!-- orchestration-plan: outcomes 8cf94f44ba943f506def0c6e89864841192b7eee790e05ec4c3db18ec015c557 -->
# Goal-driven orchestration

Keep the lead advancing every authorized outcome through design, implementation, integration and independent verification. Wait only when no useful work remains until a specific dependency clears.

## Acceptance criteria

- Reproduce premature waits and distinguish legitimate waits with CLI controls, including after context loss.
- Track the remaining goal and independent later-phase work, replan on changed inputs and prevent narrow decision references from silently settling broad design.
- Reconcile in-scope obligations, capacity, retention and reliable wake paths without forcing busywork or touching unrelated goals.
- Require current independent evidence of integrated outcomes and reject premature delivery across contributing runs.
- Route support responsibilities through configured seats with a single writer. Preserve existing recovery, authorization and distribution contracts.

## Work

- review (success): Review the proposed goal, waiting and acceptance architecture for false stops, endless loops and compatibility. Provide concrete recommendations and behavioral controls. Read only.
  - Identify unsafe transitions and mitigations across compaction and changing inputs.
- planning (integrated): Implement continuous outcome decomposition, decision discovery, capacity and later phase planning in the recorder and persistent plan. Include CLI regressions.
  - A narrow decision cannot substitute for planning all remaining work. Independent later work surfaces, and current blockers permit legitimate waits.
  - Commit: 506c9148c29e515d3c0e30e1dcf10c9497f6fe56
- waiting (integrated): Make actionable follow-ups, retained worker prerequisites and bounded wakes govern continuation and watchdog behavior. Reproduce both premature stops in CLI tests.
  - Outstanding actionable obligations prevent silent waits, legitimate holds clear on progress, and no advisory deadline counts as a scheduled wake.
  - Commit: 0c6e756cfbe0953d3d2877694099646176add6b4
- acceptance (integrated): Implement scope-aware acceptance for the combined result, across contributing runs, including changes after integration. Exercise negative controls and valid completion.
  - Evidence for one run cannot deliver unfinished sibling work. Independent acceptance checks reflect current outcomes and integration.
  - Commit: c2ac433db4efb771244606ada5e507bed133c977
- recovery (integrated): Fix recover.py save dropping the first path character for an unstaged tracked modification in the first git status row. The checkpoint included .nthplusio-skills/decisions.json while save reported nthplusio-skills/decisions.json at risk. Cover both a carried ledger and an uncarried modified source file.
  - Report exact uncommitted paths and exclude checkpointed files when the first Git status row is an unstaged tracked edit.
  - Commit: 6d0ce03ec58dac770d91928e459596b3908a5e0c
- obligations (integrated): Fix the failed final silent stop, unrelated closure question and missing local task follow-up failures in check-result.md. Cover resume, continuation, watchdog and sibling delivery. Preserve legitimate waits and unrelated goals. Own only these logic sections of run.py.
  - Failed finals require action, closure asks match the worker and unplanned local work prevents delivery across runs.
  - Commit: 4391fbfe077cb2e7eaa95077b29754eb2a3b3b76
- evidence (integrated): Bind in-place multi-file results before verification and reject subsequent edits before first check, after resume and on delivery. Preserve single-file, Git and non-file workflows. Own only evidence binding in run.py. Use check-files.py and check-result.md.
  - A post-review edit to any declared file blocks acceptance even before the first recorded check, while unchanged results pass.
  - Commit: 4391fbfe077cb2e7eaa95077b29754eb2a3b3b76
- routes (integrated): Close the indirect D1 planning bypass in check-goals.py design and check-result.md. Count actual decision prerequisites when determining whether an outcome has independent coverage. Preserve legitimate conditional topics.
  - A conditional route cannot count its sole upstream decision twice to cover an otherwise unplanned outcome.
  - Commit: e49318c5e0329ac7efb44ec885a179cb5c1816c5
- paths (integrated): Fix Git quoted filenames in recover.py save: parse NUL-delimited status correctly, including renamed paths, and filter checkpointed paths. Reproduce the spaces cases in check-result.md.
  - Report uncommitted filenames with spaces exactly and omit checkpointed notes with spaces.
  - Commit: e49318c5e0329ac7efb44ec885a179cb5c1816c5
- check (failed): Exercise the integrated candidate from a clean checkout, including compaction, dependency and evidence negative controls. Check that quota recovery preserves role assignments, attempts and worker capacity, and that a queued model change alone cannot restart a worker. Report any unmet goal.
  - Depends on: review, planning, waiting, acceptance, recovery, obligations, evidence, routes, paths

## Outcomes

- O1 · done (planned) · R1 · Distinguish stalled leads from genuine waits after context loss · review, waiting
- O2 · done (planned) · R2 · Keep independent design, decisions and work moving across phases · planning
- O3 · current (planned) · R3 · Account for every open worker and wake path, including reuse after a usage limit · waiting, check
- O4 · current (planned) · R4 · Require independent acceptance of the integrated candidate · acceptance, check
- O5 · current (planned) · R5 · Verify role-based routing across primary and backup profiles without extra authority · planning, check
- O6 · current (planned) · R5 · Distinguish checkpointed files from uncommitted work at risk · recovery, paths, check
- O7 · current (planned) · R1, R3, R4 · Reopen failed verification and keep every scoped obligation visible · obligations, check
- O8 · current (planned) · R4 · Pin multi-file results before review · evidence, check
- O9 · current (planned) · R2 · Reject duplicate design coverage through indirect decision routes · routes, check

## Decisions

- D68: withdrawn · How should I free slots for the remaining GPT‑6.3 Astra workers?
- D69: withdrawn · Can I temporarily raise this run’s five-thread limit to nine to restart work on Astra now?
- D70: answered · May I archive finished workers in this run after preserving their results, starting with the completed Astra review?
- D71: standing · When the primary hits its limit, only roles with a configured backup can start new work.

[Decision ledger](../../.nthplusio-skills/decisions.json)

## Planning coverage

- R1 · Reproduce premature waits and distinguish legitimate waits with CLI controls, including after context loss. · settled: A failed final forces a repair plan after resume.
- R2 · Track the remaining goal and independent later-phase work, replan on changed inputs and prevent narrow decision references from silently settling broad design. · settled: Design coverage must distinguish indirect references to the same prerequisites.
- R3 · Reconcile in-scope obligations, capacity, retention and reliable wake paths without forcing busywork or touching unrelated goals. · decision: D70
- R4 · Require current independent evidence of integrated outcomes and reject premature delivery across contributing runs. · settled: Bind every reviewed literal file and block delivery on outstanding sibling work.
- R5 · Route support responsibilities through configured seats with a single writer. Preserve existing recovery, authorization and distribution contracts. · decision: D71
