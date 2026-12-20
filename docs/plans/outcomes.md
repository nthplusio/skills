<!-- orchestration-plan: outcomes 3c5cedfc3f1fa8da3373c366161ab84dd8a32b4f19629e7c56e808d2fd0ff098 -->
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
- check (pending): Exercise the integrated candidate from a clean checkout, including compaction, dependency and evidence negative controls. Check that quota recovery preserves role assignments, attempts and worker capacity, and that a queued model change alone cannot restart a worker. Report any unmet goal.
  - Depends on: review, planning, waiting, acceptance, recovery

## Outcomes

- O1 · done (planned) · R1 · Distinguish stalled leads from genuine waits after context loss · review, waiting
- O2 · done (planned) · R2 · Keep independent design, decisions and work moving across phases · planning
- O3 · current (planned) · R3 · Account for every open worker and wake path, including reuse after a usage limit · waiting, check
- O4 · current (planned) · R4 · Require independent acceptance of the integrated candidate · acceptance, check
- O5 · current (planned) · R5 · Verify role-based routing across primary and backup profiles without extra authority · planning, check
- O6 · current (planned) · R5 · Distinguish checkpointed files from uncommitted work at risk · recovery, check

## Decisions

- D68: withdrawn · How should I free slots for the remaining GPT‑6.3 Astra workers?
- D69: withdrawn · Can I temporarily raise this run’s five-thread limit to nine to restart work on Astra now?
- D70: answered · May I archive finished workers in this run after preserving their results, starting with the completed Astra review?
- D71: standing · When the primary hits its limit, only roles with a configured backup can start new work.

[Decision ledger](../../.nthplusio-skills/decisions.json)

## Planning coverage

- R1 · Reproduce premature waits and distinguish legitimate waits with CLI controls, including after context loss. · settled: Exercise blocked and actionable controls, including queued switches after compaction
- R2 · Track the remaining goal and independent later-phase work, replan on changed inputs and prevent narrow decision references from silently settling broad design. · settled: Split outcomes by dependency, not phase
- R3 · Reconcile in-scope obligations, capacity, retention and reliable wake paths without forcing busywork or touching unrelated goals. · decision: D70
- R4 · Require current independent evidence of integrated outcomes and reject premature delivery across contributing runs. · settled: Require integrated independent evidence
- R5 · Route support responsibilities through configured seats with a single writer. Preserve existing recovery, authorization and distribution contracts. · decision: D71
