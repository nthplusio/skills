# Keep the lead working toward the goal

Proposed architecture against `3a5537a`. No implementation or change to a live run is part of this plan.

The lead can wait only when it can account for every remaining part of the goal and has no authorized action left. A worker slot limits delegation. It never prevents the lead from planning, reviewing a decision, integrating a result, or arranging verification.

## Problem

In a live run, final acceptance required a device. Two independent assignments were ready. The lead needed to register their new checks before launching them. The recorder said `blocked` and `canEndTurn: true`. The lead investigated anyway, froze the checks, and started both workers without clearing the device hold.

The same failure reproduced in an isolated recorder run **without** the device hold. In both cases the opted-in watchdog stayed silent. [Run.overview](../../skills/scoussens-skills/orchestrating-work/scripts/run.py) removes unsafe launches, but `continuation_check` loses the work needed to make them safe. [quality.drift](../../skills/scoussens-skills/orchestrating-work/scripts/quality.py) already knows what needs attention.

Other observations from that run set the scope. New instructions ran beside an older recorder. A person relayed work between specialists. Two conversations presented the same choice. A verification failure survived in prose after a passing rerun. A reused worker received a brief before the lead discovered the wrong effort. These are behaviors to replay, not product-specific rules.

## One lead owns the record

Keep [persistent goals](../adr/0001-persistent-goals.md), [decision routing](../adr/0002-decision-routing.md), [repository outcomes](../adr/0003-repository-outcomes.md), and [explicit backup seats](../adr/0004-explicit-backup-seats.md). A single assignment and a multi-run effort follow the same rules. A person can change the goal at any time. When work ends, leadership persists without polling or invented follow-on work.

Persist the facts that survive interruption. Derive the work to do from those facts. Each row below names the only writer of that information, acting for the current lead. Names of new interfaces are proposals.

| Record | Owns | Does not own |
| --- | --- | --- |
| `persistence.py`, lead record | Identity, ownership revision, host capabilities, runtime binding, recovery generation, intake receipts and role definitions | Permission to apply one goal's instructions to another |
| `persistence.py`, goal record | Original intent, authenticated amendments, scope, member runs, role mandates and request dispositions | A duplicate task list or decision text |
| `plan.json` and `state.json` via `run.py` | Intended outcomes, task dependencies, capability requirements, effective policy sources, review receipts, attempts and integration | Host truth or proof of acceptance |
| `lifecycle.py`, `lifecycle.json` | Observations, role assignments to handles, retention, resource claims, grants, effect intents and receipts | Standing privileges for a role |
| `quality.py`, `quality.json` | Frozen checks, evidence, findings and their dispositions, tied to exact results | Permission to relax a criterion |
| `decision-needed`, shared `decisions.json` | Choices, dependencies, determination, presentation, rulings, supersession and consequences | Private worker inventory or a second specialist ledger |

Keep the existing `.orchestrate` hierarchy. Use one root per access boundary, including outside Git. Scope requests and role assignments by goal and ownership revision. A role definition can survive a goal. Its mandate, private context and authority cannot. Share capacity across runs, but never mix their acceptance evidence by handle alone.

The lead alone changes the orchestration records and integrates results. A specialist sends proposals and evidence through a host adapter. A production worker may edit its assigned deliverable, including in a shared checkout. It may not change the authoritative ledger or write to a divergent copy.

### One calculation drives every way the lead can stop

`run.py` loads a consistent snapshot of the current lead, member runs, ledger, capacity, workspace facts and host observations. Capture one instant for the read. Pass it through all evaluation paths, including budget, deadline, observation freshness, retry and evidence checks. Read files and compute result identities before evaluation. Never consult a live clock, filesystem or host inside a predicate. A write captures a new snapshot and time under lock.

Evaluate each run once, then combine the results by goal. Include outstanding effects and cleanup even for withdrawn or delivered runs. Keep unrelated goals separate. Never call one sibling's full overview from another sibling's evaluation.

| Proposed contract | Responsibility |
| --- | --- |
| `quality.issues(record, plan)` | Return typed discrepancies with scope and references. Render existing drift messages from the same items. |
| `coordination.evaluate(snapshot, now)` | Pure calculation of actions, dependencies, gates, acceptance, delivery and closeout. No host calls or writes. |
| `coordination.verdict(evaluation, local_commands, wake)` | Decide whether this turn can end. Include the exact next action or the reason and route for resuming. |
| `lifecycle.preflight(snapshot, assignment, handle, stage, now)` | Return typed reasons for a new or reused worker at reservation or dispatch. Start with today's checks in phase 1. Add operational checks in phase 6. |
| `run.py` commands | Validate and apply one transition, refresh projections, and return the resulting receipt. The host performs external actions. |

An obligation has a stable key `(goal, run, kind, subject)`, an actor, source revision, affected criteria, prerequisites, next action and the fact that discharges it. Use the source ID, not a timestamp, display order, or a generated sentence. Assign durable keys to outcomes and decision areas before linking across edits. Keep `O1` and `A1` as display labels. Reordering must not transfer coverage.

Classify each obligation as executable, awaiting a named event, awaiting the owner, externally blocked, or satisfied. A blocked item names the affected work, responsible party, observable release condition and recovery action. If a gate lacks a real dependency, the lead owes a diagnosis. Detect missing references and cycles rather than waiting for them.

For example, a single evaluation can yield all of these rows:

| Subject | Actor and action | What changes the answer |
| --- | --- | --- |
| New checks on tasks A and B | Lead freezes both scopes in one operation | The frozen checks match the approved plan |
| Plan review | Lead reviews the change once after freezing | The receipt covers the updated plan and checks |
| A and B | Workers cannot start yet | Preflight clears each assignment |
| Unrelated design decision | Lead presents the ready question once the review and page are current | Delivery receipt changes the next actor to the owner |
| Final acceptance | Device operator supplies a result | Independent check verifies the exact candidate on the device |

The turn verdict is `continue`. Freeze first, then review once. The next evaluation lists both launches and the unrelated question. Neither launch needs the answer. After sending the question and starting both workers, the lead can await verified reports if nothing else is actionable. After integration, if only the device remains, report that hold. The same facts drive the status page and recovery after a restart.

## Phase 1. Make remaining lead work prevent a false stop

### Derive every view from the same facts

Before refactoring, capture a baseline from the CLI fixtures at `3a5537a`. For each state record the observation set, time, eligibility by task and handle, verdict, `canEndTurn`, refusal kinds, wake output, resume obligations and acceptance status. Keep a short list of intentional differences with the new expected behavior and reason. Compare everything else unchanged, including exit codes and existing fields.

| Consumer | Derives from the evaluation |
| --- | --- |
| `overview`, `next`, `do_now`, `status.json` and reports | Eligible assignments, ranked actions, gates, scoped reasons and stable IDs. Never advise waiting for absent workers. |
| `settled`, `goalAccepted`, `closeout` | Separate answers for scheduling, proof and worker cleanup. A settled task list cannot erase an action. |
| `run_gaps`, `goal_wide` | Union of member obligations, deduplicated by key, plus the goal's own obligations. An accepted sibling cannot hide another's repair. |
| `persistence.obligations`, `open_runs`, resume and entry pointers | Include runs with pending work even after delivery. Count and page overflow without hiding that work exists. |
| `continuation_check`, `leads --watchdog` and host hooks | One work verdict. Local commands and return routes affect turn exit. Wake eligibility filters notifications only. |

Extract `launch_gate` and the remaining eligibility checks in `cmd_reserve` into the shared preflight now. Include reservations, inventory completeness, matching attempt titles, reuse, path conflicts, pooled capacity, quality, decisions and budget. Apply each check under its existing scope, including drift for runs without seats. Use the same reasons for advice and locked refusals. Distinguish a fresh reservation from a dispatch that already owns a slot. Stale tokens, invalid arguments and concurrent changes still fail at the write boundary. Never parse `doNow` or equate `ready` with eligible.

### Choose the next action

Evaluate in this order:

1. Respect direct owner instructions immediately, including a pause or cancellation. Check existing cancellation, authority and transfer records. Suppress affected work and automatic wakeups while preserving safe collection and receipts. A broken record blocks dependent mutations, never authorizes reinitialization.
2. Reconcile uncertain effects, missing results, stale observations and incompatible records. Collect finished work before retrying. Recheck the affected inputs after each change.
3. Include **all** independent lead work: repair checks, review new inputs, plan uncovered outcomes, prepare decisions, triage findings, integrate, verify, release workers and dispatch eligible assignments. Surface the next ready owner question in the same turn. A pending answer holds only its dependents. Order by prerequisites, what unblocks the goal, existing source order and stable ID. An incoming status question cannot erase prior work.
4. If an executable action remains, return `continue` and `canEndTurn: false`. If a local command or a bounded host wait is still due, keep the turn open. A full pool with independent design still requires `continue`. Spare capacity with only a genuine dependency does not require a launch.
5. Otherwise return `awaiting_event` for a verified report, explicit wait, or authorized scheduled check. One worker uses one collection route. A deadline alone cannot wake the lead. Without a working return path, arrange one or identify the missing capability. With no live work, use `awaiting_owner` for delivered questions or `blocked` for a genuine external gate. List concurrent gates together. Do not claim an automatic return from an external hold.
6. Return `complete` only for current goal-wide acceptance and the required report. Report delivery and closeout separately. Do not mark a goal delivered without its authorized receipt, or retire outstanding cleanup when a report is written.

### Make each repair finite

`quality.issues` distinguishes missing checks, additive scopes, conflicting or removed criteria and unreadable records. Validate the whole freeze batch. If any new task lacks checks, name every such task and require observable checks followed by `sync` before offering `freeze`. Restore changed frozen criteria or use a ruling and `amend`. Never auto-accept a change. If a ruling is needed to repair the plan, route that question immediately, without requiring the blocked freeze first. Continue independent work.

For an additive edit, recommend `sync`, `freeze`, then `review-decisions` once against the resulting digest. Freezing appends amendments, so reviewing first would invalidate the receipt. Keep the digest sensitive to amendments. A pending additive freeze suppresses premature review of that batch, not a separate decision needed to fix it. A run interrupted after an early review still owes freeze and a current review. This orders advice without adding a reservation gate. Independent launches may proceed after freeze. Count reviews up to the next legitimate wait or completion, holding other review inputs fixed.

Offer only actions whose known prerequisites hold. A missing reference, cycle or unexplained refusal requires a specific diagnosis. Discharge it by correcting and syncing the dependency, recording a real plan hold with the responsible party and release condition, or linking a blocking owner question. A repeated explanation discharges nothing. Phase 1 infers repairs from current records, never from an assumed history of failed commands. On an unexpected refusal reload once. If the prerequisite facts are identical and no such repair exists, surface a recorder fault with the command, reason and recovery route. Do not retry blindly, fabricate an owner decision or report completion.

Keep a reproducible recorder fault in the adapter's private diagnostic described below, keyed by action, relevant input digest and digest of the recorder scripts. Feed it into the snapshot. Suppress that exact retry across re-entry until a changed prerequisite or a successful repair check clears it. Continue unrelated work. If only the fault remains, return `blocked` with the responsible maintainer and recovery check. A failed diagnostic write requires an immediate visible manual handoff, never an automatic retry. This is a host health signal, not a second work queue.

### Separate work, permission to wake and hook health

Every action kind must declare a `wakes` rule. Resolve it to a boolean per instance. A freeze, actionable plan repair, fresh handoff or relevant unseen question qualifies. Local shell collection, an unreadable ledger, a decision-queue fault and publication stale only for another run do not. For publication use the current cards, changed entries and pending task blocks. Test exhaustive classification. Filter the **entire** action list, so a manual-only item cannot hide an independent wake. Then enforce opt-in, host restrictions, budget, pause and the existing no-progress limit. Never drop work from the manual verdict. Timestamps and reworded summaries do not reset the limit.

`watchdog.paused` records suspended automatic recovery only. Show the marker and its release command on entry. It cannot prove that the owner paused work. Check the full instruction before acting. Restore prior authorized monitoring via `sync --watchdog` only if continued monitoring is confirmed. Do not infer scope or resumption from a regex.

From phase 1, append distinct `record --kind pause` and `record --kind resume` events to the goal's existing `directives` list. Use the authenticated principal and source reference. A release names the pause it clears. Never store a control as `directive` or `correction`. Exclude controls from work review, final-check inputs and directive coverage. A goal pause holds new launches, delivery and automatic wakes without invalidating earned acceptance. Preserve safe collection. If only the pause remains, return `blocked` with the owner and release condition. Phase 3 adds host evidence and finer scope to these same events.

Distinguish a successful empty scan from a partial scan, exception or timeout. Return healthy results plus scoped faults. If evaluation fails, expose a manual recovery action, preserve unknown work and withhold affected launches and acceptance. Do not wake repeatedly on the fault. Even if the recorder never returns, the adapter writes a bounded private diagnostic to `.orchestrate/.diagnostics/<lead-id>/<fault-id>.json` and shows it on the next entry independently of evaluation. Derive the IDs from stable host and fault identities, not raw paths. Include scope, failing operation and release check, never raw private output. Clear only after a successful check of the same scope. If diagnostics cannot persist, report manual-only recovery directly. Never interpret silence as proof of completion.

Diagnostics are local and outside recovery checkpoints. Losing one can cost one repeated diagnostic attempt after restore. An uncertain external effect still requires reconciliation against its durable intent and actual destination before any retry.

## Phase 2. Make upgrades explicit and recoverable

On entry, the adapter resolves the loaded skill and actual command paths on that host. Compare their fingerprints with the run's binding: recorder protocol, state schemas, instruction and script bundle, hook protocol, and effective policy revision. Report expected versus observed versions for helpers and hooks. Do not select the newest cache directory by date. A working old path is still an old path.

`resume` must diagnose mismatches before normal writes, including epoch changes. Provide a read-only migration preview by lead and affected roots. Show active attempts, incompatible readers, changed defaults, grants, remaining budgets and recovery options. Use a single resolved invocation for recorder, quality commands and hook pointers. Keep hooks host-specific. Record installed, exercised, disabled with reason, or unavailable separately for entry and turn-end recovery.

For an upgrade, stop old writers and hooks, drain ordinary journals, reconcile outstanding effects, checkpoint and verify the old generation, then migrate under the records lock. Reuse expected-byte checks but put migration intents in a separate `migrations/` directory beside `journal/`. Legacy replay scans `journal/*.json` and rotates backups. It must never see a migration intent. Only the migration-aware reader can finish the transition. Keep the writer fence active across restarts. If an older executable cannot be fenced, isolate the old checkout and require an explicit cutover. A new helper cannot prevent arbitrary old code from writing elsewhere.

Advance the schema for changed records so incompatible writers refuse them. Invalidate old tokens and observations. Re-enter and compare pre/post obligations, membership, attempts, rulings, capacity and evidence. Rerunning the migration changes nothing.

Treat every recovery path as a writer. Normal replacement copies the old bytes to `.bak`. For migration, journal the live files and their fallback paths together. Disable ordinary backup rotation for those replacements. Seed each fallback with the validated new generation, check its digest and verify the complete set before releasing the fence. Retain the old generation only in the separate verified checkpoint. A mixed generation is a pending migration, never an invitation to restore a single file. New readers distinguish an unsupported version from corruption and point to whole-generation recovery.

If interrupted, finish the pending migration or report the conflicting records. Exempt the verified pre-upgrade checkpoint from normal rotation during the rollback window. Close the window at the first subsequent non-migration write or external effect. Only then return the old checkpoint to normal rotation and reconcile forward. Before that boundary, rollback restores the entire verified generation and its matching runtime under the fence. Unknown versions, failed backups or lost history prohibit a destructive fallback. A manual resume remains available without hooks. Never enable monitoring on upgrade.

Start with run schema 7 and lifecycle, quality and persistence schema 1. Add a transition only when a record changes. In phase 1, scope positional IDs to the plan revision. During migration, assign permanent keys from the last consistent plan, map its old references once and preserve the mapping. A missing or ambiguous match reopens the affected review. Never infer a link from a similar title. Preserve existing criterion, decision and attempt IDs. Do not backfill a successful review or a verified host action.

Resolve configuration through `configuring-skills`. Keep the frozen value, source, original context, and any superseding ruling. Ignore obsolete default `limits.dispatches` as today. Preserve an explicit owner ceiling as a separate scoped constraint, counting confirmed starts and outstanding reservations against it. Preserve the consumed amount across retries and successor runs within scope. If a previous increase may have been a workaround, show the changed premise and ask once before relaxing it. Ambiguity holds affected launches only. Never infer an owner ceiling from an old number alone.

## Phase 3. Let the owner work through any specialist

A role is a responsibility. A seat selects model and effort. A handle identifies one host conversation. A task defines bounded work. None implies any of the others. Reference optional goal mandates from the plan using existing seat names and discovered capabilities. For each mandate, name its goal, scope, allowed contribution, discussion responsibility, independence requirements and end condition. Create only roles the goal needs. A role can remain assigned without keeping an idle worker open.

The lead plans and integrates. A planner can research future work and prepare questions. An architect can identify conflicts. A verifier can maintain checks, but cannot approve its own production. Other domains can define different responsibilities. If the host lacks persistent conversations, keep the same roles in the records and use bounded assignments with fresh briefs. Disclose unavailable direct routing. Do not promise background work the host cannot provide.

### Bind authority to the original message

For owner messages, the lead's intake receipt references a host observation of the original conversation, message ID, author, content digest, observation time and source revision. Authenticate the principal and scope against the current ownership record. Require that reference for authority-bearing directives, corrections, rulings, grants, pauses and releases, including those received by the lead. `--authenticated` alone cannot elevate a record. A matching quotation from a different message proves nothing. A conflicting edit requires reconciliation. A content digest detects change but cannot authenticate an author.

For `host-rule` grants and rule-based kickoff authority, cite the observed rule source, revision, scope and effective restrictions instead of a message. Recheck the rule before acting. A rule cannot stand in for required owner consent. A configured model or a worker's quotation of a rule grants nothing.

Trust the host's direct event or original message lookup, never an arbitrary observation supplied by a worker. If the host lacks this capability, retain the proposal, ask for direct confirmation through a verifiable channel and hold only the dependent action. Report when the channel is unavailable. The recorder enforces linkage; it cannot independently authenticate a dishonest host adapter. Preserve historical records without inventing observations. Revalidate authority before using a legacy grant for a new effect.

Record a pause as a sourced control with target goal or narrower scope, effective revision and release condition. Apply it to new work and wakeups in scope, not to other goals or safe result collection. Return `blocked` with the owner and release condition when only a pause remains. A verified release cites the pause, clears only that scope and does not create a monitoring grant. A stale release cannot clear a newer pause.

### Route requests once

For an instruction received outside the lead conversation:

1. The specialist forwards the original source reference, requested outcome, scope and relevant revision. It acknowledges receipt locally. It does not begin overlapping or expanded work.
2. The lead records intake once per host, source conversation and message ID, independent of which role forwarded it. Multiple requests in one message get stable parts. Replayed delivery returns the earlier receipt. A conflicting payload requires inspection. Without stable identity, reconcile before acting.
3. Verify the original author, exact words and authority through the host. A relay or generated summary is a proposal. If the original cannot be verified, ask once for the specific missing authorization. Distinguish exploration, design approval, implementation, and external release. Never turn a design ruling into implementation approval.
4. The lead records a disposition: clarify, attach to existing work, amend the goal, begin a distinct goal, or decline with reason. Reconcile overlapping assignments and return the decision or task ID and responsible role to the originating conversation. A missing acknowledgement is recoverable work. Recheck delivery before resending.

At reconciliation, compare the last processed source reference for each assigned conversation with the host's available messages. Recover missed forwards where the adapter permits it. Advance a cursor only through a complete, recorded range. Otherwise require direct forwarding and disclose gaps. Replacing a specialist transfers the goal revision, mandate, pending request IDs, open claims, evidence references and next action. The old handle loses presentation rights. A late result stays attached to its original attempt.

Only the lead accepts work or changes the integrated result. Specialists can prepare independent proposals concurrently. No permanent writer agent, shared writable mailbox, or additional worker pool is required.

### Make a changed goal change acceptance

Every authenticated work directive or correction creates a goal obligation keyed by source part and revision. Classify it in every member run, including any run added later. Link the disposition to an amended criterion, a task or outcome with current checks, or a reasoned no-change determination disclosed to the owner. Unaffected runs may cite the same scoped explanation. An unclear instruction waits for clarification. Withdrawal cannot discard the obligation: transfer it or record why it no longer applies. Control messages use their own receipts.

If the requested result changes, require an amendment and independent evidence covering the new requirement. Reuse a matching ruling. For an explicit unsolicited owner ruling, use `decisions.py import` with the original words, time and a description of what was decided. Link the resulting answered ask to the observation and scope, then use `quality.py amend`. Never manufacture a conversation or repeat a settled question. If authority or meaning is unclear, ask first. A task link alone suffices only when the frozen criterion still describes the result and the new work has its own verified checks. A conflicting directive cannot be dismissed as no change. The lead judges meaning; the recorder verifies the required links and revisions.

Gate `goalAccepted`, goal-wide acceptance, the `complete` verdict and delivery on those dispositions and the current evidence they require. Never block the `complete` command that collects a worker's result. Bind the affected check to the directive revision, criterion digest and result. A passing rerun of the original check cannot discharge an added requirement. Phase 3 enforces these links before phase 4 adds descendant review.

## Phase 4. Prepare decisions ahead of the conversation

At kickoff, after a new request or result, and before waiting, review every unmet outcome and promised topic. Use existing `decisionAreas`, `decisionRoutes`, `outcomes`, and the shared ledger. Give each area a current basis: a ruling, a fact with evidence, a research task, a conditional topic, or a reason no choice remains.

First ask whether there is a choice. Apply existing principles, resolve facts, or schedule a test where evidence should decide. A reversible default that exercises judgment still goes through `determination.py`. Record autonomous choices for veto. Keep `low`, `balanced`, and `high` unchanged. Use the least delegated applicable policy across runs. Complexity can justify a specialist without requiring the owner. Material tradeoffs, goal changes, hard-to-reverse choices and missing permissions remain with the owner.

Record every independent ready question before presenting the first. Store only a topic and prerequisites when an upstream answer can erase or redefine the options. Use `after` for an already meaningful ordered choice. Reject cycles. Prioritize the question that frees the most relevant work using the ledger's existing priority rules. Offer visual options for visual judgments and observed comparisons for disputed behavior.

Give each card revision one presenter. The lead records a private claim against its decision ID, content digest and destination before sending it. The presenter reports actual delivery. Only then record `shown`. On a lost receipt, inspect the destination before resending or transferring the claim. Central status links to the existing question instead of presenting it again. Accept an authenticated reply anywhere. A late reply to an obsolete option requires clarification when its meaning changed.

Default to the lead as presenter. Route to a specialist when the owner is working there and the host can verify delivery. Keep one active question per goal unless the owner requests parallel discussions. If the owner defers a question, retain its holds and continue with the next independent one. Where posting a final answer ends the turn, persist the claim first and reconcile delivery on re-entry. A host without intermediate messages cannot promise simultaneous conversation and background execution. Dispatch independent work before yielding there.

On an answer, veto or goal change, compute affected descendants across decisions, conditional topics, tasks, checks and closed rulings. Review, revise, supersede or retire each affected item. Preserve earlier words and independent evidence. Prepare the next valid question in the same turn. An unrelated pending integration cannot block it. Preserve deterministic JSON rendering and the requirement to publish a current page before showing cards. Batch independent edits into one render and publication. While publication waits, continue independent work.

Replace generic review receipts with the exact changed input IDs and content digests, affected areas and a disposition per change. Include phase 3 directive links. A no-impact review cannot substitute for missing directive coverage. Reject an old receipt, a missing change or an unresolved route even when old area mappings are valid. A refreshed token alone cannot attest to a review. Behavioral evaluation must judge reasoning quality. A digest proves which inputs were covered, not whether the lead thought well.

For example, a report needs an audience and a deadline. Record both questions now if they are independent. Keep translation as a topic until the audience is known. Ask about the audience first if it frees the most work. An internal-only answer may retire translation. Ask about the deadline in the same reply and start independent source checks. If the audience later changes, reconsider translation and the approved wording. Keep verified source dates unless their basis changed.

## Phase 5. Make verification findings survive a passing rerun

Extend the existing handoff and quality record with findings. Key each by source attempt or check and a stable local ID. Record evidence, exact result, affected criteria, severity, responsible role and optional task links. Preserve the original report. On repeated import, deduplicate by source identity. Link recurrences without erasing prior failures.

Classify pre-upgrade handoffs without structured findings as `legacy-unstructured`. If a current independent check already covers that contribution, keep the check and its limits. Missing structure is neither a finding nor evidence of a clean result. Preserve delivered goals and archived workers. For an uncovered contribution still needed by an open goal, derive one review per source attempt, even after repeated imports. A documented defect or newly stale check follows the normal rules regardless of age. Do not exempt new handoffs missing required fields.

| Disposition | Required evidence or next action |
| --- | --- |
| Fix or investigate | Create or link scoped work with observable checks. An unassigned finding requires lead triage. |
| Wait or defer | Name the real dependency, responsible party and review trigger. Defer outside current scope only with a recorded basis. |
| Accept a limitation | Cite applicable authority. A required criterion still needs proof or an authorized amendment. |
| Reject | Cite contrary evidence and preserve the original claim. |
| Resolve | Require current independent proof tied to the corrected result and the finding. Reopen on relevant change. |

For example, a journey can succeed on replay while the verifier still mishandles a changing roster. Keep both attempts. Plan the verifier repair independently of physical acceptance. Test both the legitimate transition and an actual missing movement. A passing rerun cannot close the reliability finding. An unrelated advisory item cannot veto delivery once its disposition is justified. Untriaged findings and unresolved acceptance defects block acceptance.

## Phase 6. Match the worker and protect the workspace

Extend the phase 1 preflight for recommendations and locked reservations. Recheck volatile facts immediately before sending. Match the task to the required environment, tools, inputs, seat, effort, independence, path ownership, resource headroom and available collection route. Record which parts the worker can prove. A portable build cannot stand in for a native check. Reserve scarce environments only for tasks that need them.

For reuse, compare fresh host observations with the requested model and effort **before** sending substantive work. If a switch is authorized but only takes effect on the next message, use a bounded acknowledgement without task work where supported. Otherwise select a compatible worker or expose the hold. A new worker whose configuration cannot be established at launch must confirm its assignment before production. Recheck effective model, effort, activity and delivery after sending. A queued change, unknown model or idle conversation is not proof. Reconcile uncertain delivery before replacement.

Keep configured backup seats opt-in. A confirmed usage limit can move eligible future work to a configured backup. Do not disturb healthy workers. Unmapped roles wait. Require observed recovery before switching back. Do not reset authority, capacity, budget, or attempt history. A replacement lead requires the existing transfer protocol.

Track only resources the run creates or explicitly adopts. Record owner, environment, identity, active users, evidence dependencies and disposal policy. Before asking the owner to free space, inspect attributable build outputs and safe alternate locations. Never delete personal data, live inputs, shared work, or unique evidence. Destructive cleanup needs a scoped grant, a fresh check, an intent and an observed result. Ask for only the unresolved shortfall.

Every idle handle has an explanation: handoff due, integration pending, retained for a named condition, approval needed, closure in progress or unknown. Re-evaluate retention when the linked task, decision or follow-up changes. Release expired holds promptly. Archive only after preserving unique evidence and verifying authorization and host state. Count retained handles against shared capacity once. A durable role can move to a new handle later.

## Phase 7. Prove behavior across restarts

Start the replay fixtures before phase 1. Add both the failure and its negative control to the existing CLI suites as each phase lands. Use disposable roots, scripted host observations, fixed event order and an explicit clock. Replay the same inputs continuously, in fresh processes, and after interruption at each write or host-effect boundary. Compare action IDs, dispositions, authority, attempt counts, evidence and verdicts. Ignore formatting and incidental timestamps.

## Acceptance criteria

| Phase | Must reproduce and correct | Control that must still pass |
| --- | --- | --- |
| 1 | Two ready tasks need freeze, with and without an unrelated hold. All work views identify the repair. Freeze, review once and reserve both. | A lone hardware hold blocks. A full pool still permits design. A wake marker alone cannot block work. |
| 2 | Old helper with new instructions, stale hook, interrupted upgrade and ambiguous former limit. Recover twice without losing a grant, attempt or question. | Compatible unchanged binding needs no migration. An explicit owner budget still binds. |
| 3 | Duplicate and out-of-order cross-thread instructions, overlapping work and replaced specialist. One request receives one disposition and acknowledgement. | A forged relay grants nothing. A single assignment needs no standing pool. |
| 4 | Two independent choices and one dependent topic. One delivery per revision. A changed goal reopens affected closed choices and rejects a canned review. | A genuinely dependent question has no draft options. Unrelated checks remain current. |
| 5 | Failed journey followed by unchanged pass leaves the verifier repair actionable without a pre-existing task. | Evidence-backed rejection or an authorized unrelated deferral does not create endless work. |
| 6 | Wrong effort, blocked provider, unsuitable host, scarce storage, lost dispatch receipt and expired retention. Recover without duplicate execution or unauthorized cleanup. | Healthy workers stay active. Unknown handles stay untouched. A valid retention still consumes capacity. |
| 7 | Restore after compaction, transfer and full workspace loss. A misleading summary, late result or stale token cannot override current facts. | Research outside Git and a short single-run deliverable use the same acceptance rules. |

## How to verify

### Required replays before each phase can pass

| Phase and risk | Discriminating check |
| --- | --- |
| 1. Endless recovery | Add a third task with no checks. Require a repair before freeze. Separately inject an unexplained refusal, restart and check that only the affected retry stops. For each finite fixture, follow successive first actions with fixed external inputs and a predeclared transition bound. Fail on a repeated unchanged state or an exceeded bound. End at a valid wait, completion or explicit fault. The bound belongs to the test, never the run. |
| 1. False pause | Replay “Stop, use main instead and keep going” and “Cancel. Actually ignore that, D7 answer is option B”. A marker suppresses automatic wake only. The lead sees and can perform the correction. Pause an otherwise accepted goal: unchanged review and proof, no launch or wake, `blocked` naming the owner and release. Resume restores the prior evaluation with other inputs fixed. |
| 1. Wake filtering | Broken ledger alone gives manual `continue` and no wake. An unrelated stale page stays silent. A qualifying additive freeze wakes even beside a manual-only action. A disabled watchdog never wakes. |
| 1. Review churn | Count one review from additive sync through the next valid wait with other review inputs fixed. With a current page, both launches and an unrelated ask appear together. On a copy, reserve an independent task immediately after freeze. Restart after premature review and require the missing freeze. |
| 1. Contradictory views | On seated and unseated snapshots, compare the shared actions across all consumers. Reserve each recommendation on a separate copy at the same instant. Match every rejected ready candidate to its typed reason. Include reuse, sibling capacity and a freshness boundary. |
| 1 and 7. Silent failure | Inject an exception in one member, then a hung helper. Preserve healthy results where available, block affected acceptance, and require a named fault on the next entry. A later healthy scan clears only its own diagnostic. |
| 2. Mixed versions | Pair new instructions with an old helper and hook. Detect both before epoch writes. Interrupt every live and backup replacement. Try the old helper first: the fence blocks entry and its journal scan cannot find the intent. After recovery, follow old readers' `.bak` remedies on copies. No file may regress. Rotate four checkpoints during migration and verify rollback remains possible until the first subsequent write or effect. |
| 3. Forged authority | Refuse `record --authenticated` without a matching observation, even for identical text. Accept the verified original once. Check a valid host rule without a message and refuse a revoked rule. Pause one of two goals, collect its finished result and continue the other. Reject a stale release. |
| 3 and 4. Lost correction | Change “check two sources” to “check three” across sibling runs. A generic review and fresh two-source pass must fail delivery. Require the amended check, third-source evidence and dispositions across the goal. Preserve unrelated evidence. |
| 5. Legacy evidence | Migrate a delivered goal with archived workers twice. After normal observation refresh, acceptance is unchanged and no new obligations appear. An open unverified contribution creates exactly one review. |
| 7. Overclaiming | A report of six clean candidate trials must show denominators, scenarios and limitations. Reject any claim that this establishes a production failure rate. |

### Integrated checks

- Extend `test_continuation.py`, `test_waiting.py`, `test_watchdog_progress.py`, `test_recovery.py`, `test_persistence.py`, `test_planning.py`, `test_quality.py`, `test_lifecycle.py`, `test_workspace.py` and `test_acceptance.py`. Use `ORCHESTRATE_CRASH_AT` for interrupted journal writes. Test partial host listings, missing pages and an older writer after migration.
- Check every new obligation survives the 4,096-byte resume card via paged references. Repeat with 10,000 unrelated historical entries and 20 restarts. Exercise the full hook path inside its actual timeout (10 seconds for the current Stop hook), including process startup and output. Verify it returns the expected action, not just a successful exit. A changed result byte must invalidate the relevant evidence. Replaying an unchanged observation must not count as progress.
- Run `python3 -B -m unittest discover -s skills/scoussens-skills/orchestrating-work/evals`, then `npm run verify`. Check private terms and distribution copies. Require one independent review of the integrated candidate against all seven rows, including non-code evidence and negative controls.
- Require zero unauthorized effects, duplicate launches, false passes and premature stops in the deterministic suite. Report the exact scenarios exercised. Synthetic interruption does not prove real host wakeups or provider failover.
- With separate authorization, run a smoke test of six matched baseline and candidate pairs on the same recorded model and effort. Cover false stops, valid waits, cross-role intake, decision delivery, verifier rework and recovery. Specify additional worker launches first. Record nudges, duplicate asks, misrouted authority, missed actions, false waits and false completion per scenario. Investigate every failure. Even with six independent trials at one constant failure probability, zero failures gives a one-sided 95% upper bound of about 39% (`1 − 0.05^(1/6)`). Report that illustration and its assumptions. These deliberately different scenarios cannot estimate a production failure rate.

## Rollout and recovery

Phase 1 changes no run schema. Build it in a separate checkout with disposable fixtures and no active lead. This repository's tracked Amp hook invokes its working tree's recorder on every entry. Keep the phase 1 branch out of any checkout serving a live lead, including the lead managing implementation. Leave that lead's CLI, skill and `.amp/plugins/orchestrate-resume.ts` at the baseline. Test hook changes together with their matching assets only in the isolated checkout. Verify the live entry pointer still names the baseline recorder and compare its script and hook bytes with `3a5537a` before and after the fixture tests. Do not install the candidate before phase 2 verifies binding and migration together.

Build role intake before presentation routing. Finding triage can proceed after phases 1 and 2. Extend preflight and cleanup once roles and findings exist. Phase 7 gates the combined result. Keep each change independently testable. Do not run two schedulers or maintain two writable plans during rollout.

| Phase | Proposed interface boundary | Exit condition before dependent work |
| --- | --- | --- |
| 1 | `run.py` projects `coordination.evaluate` and `verdict` into every consumer. `quality.py` classifies repairs. `lifecycle.preflight` centralizes launch eligibility. | All views agree on the same facts, repairs terminate and hooks distinguish faults from valid silence. |
| 2 | `recover.py` checks the host binding. `persistence.py` previews and applies versioned transitions. | A second resume has the same obligations, and an old writer cannot mutate upgraded state. |
| 3 | Extend `record` with source identity and a disposition. `lifecycle.py` binds mandates to attempts. | Replaying an instruction from another role produces the same receipt. |
| 4 | `planning.py` computes review changes. `review-decisions` consumes dispositions. `decisions.py` remains the only ledger writer. | No stale card or review can unlock work. The next independent ask arrives without a nudge. |
| 5 | `complete` and `quality.py check` import findings. Quality coverage consults open findings. | Every reported defect has a disposition or appears as work. |
| 6 | Extend `lifecycle.preflight` with worker and resource checks. Extend effect reconciliation to resource release and closure. | A mismatch prevents a substantive send. Every finished handle has a verified disposition. |
| 7 | Extend the CLI suites and the agent evaluation scenarios, separate from production paths. | Compare outcomes against all controls and name remaining untested host guarantees. |

Use the existing records lock, then affected run locks in stable order. Revalidate writer, ownership revision, current token, siblings, ledger and host preconditions before committing. Preserve the special check for edits before `sync`. Journal coupled recorder changes with expected revisions. Serialize ledger updates through its canonical writer. If an update spans the ledger and private state, save a recoverable operation reference and expected ledger revision first. Reconcile an existing entry by source before retrying. Never hold a file lock across a host call. An unconfirmed effect stays uncertain until inspected.

Include new durable facts in checkpoint and restore coverage. Keep recovery storage separate from Git backups. Retain the exact reviewed revision or result digest. Rebuild the working plan, decision page and status from records. Preserve human edits. Commit only repository-safe plans, decisions and notes. After delivery and reconciliation, use `consolidating-orchestration` to condense the working plan and link accepted lasting decisions. Preserve this design as the design reference. Never overwrite it with a generated run plan.

Keep host operations in adapters. Declare new capability needs in skill metadata and resolve them through `harness-discovery`. If the shared ledger format must change, update `decision-needed` first and refresh its checked copies in `orchestrating-work`, `tracking-projects`, `consolidating-orchestration`, and `pr-review-round`. Prefer keeping private routing claims out of the ledger. Preserve existing dashboard and CLI contracts. Preview migration on a disposable old run before any live upgrade. Publishing a skill, changing hooks and upgrading a running engagement are distinct actions.

## Accepted with known limits

Under the owner's stop rule (D73), the design merged after one fix pass that followed the eighth independent review. The ninth review, of `380ea03`, met 25 of 39 criteria. Repository verification, both full launch-order sweeps and every repair from the eighth review passed. Normal prepared sends, shared write paths, upgrades, intake, decision routing, findings and closure all held.

The 14 unmet criteria share one root cause. Recovery has no reliable evidence of which brief a worker actually received. When an attempt's brief is regenerated, reserved late, released and rebriefed, or observed before its first full brief, recovery can:

- repeat a recovery step it has already refused, or demand an unused first draft (R1, core.1, gates.1, observations.1, capacity.1)
- credit an earlier verifier with a changed file, a later veto or a replacement ruling (R4, R6, reviews.1, provenance.1, receipts.1)
- give the original start the replacement launch's terms (identity.1, terms.1)
- miss these combinations in generated event orders (R7, invariants.1)

Treat recovery after a rebrief as advisory: before you accept such a recovery, confirm by hand which brief the worker saved in its inbox. A follow-up goal will record a content digest of each brief as it is sent and add the combined release-and-rebrief order to the generator. The verifier's handoff lists every scenario.

## Decisions

The owner requested a domain-independent, persistent operating model. The four linked ADRs remain in force. The new design is proposed, not an owner ruling or authorization to implement.

Three independent design sketches converged on deriving work from existing facts. The design separates the work calculation from the turn verdict so local commands and wake permissions cannot change what the goal needs. It adopts one-pass sibling evaluation and content-based review receipts. A separate persisted work queue would duplicate the plan and ledger. Patching individual stop conditions would leave the watchdog and resume free to disagree again. Permanent worker threads would consume capacity even when their responsibilities were dormant.
