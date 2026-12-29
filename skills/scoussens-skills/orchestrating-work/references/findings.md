# Findings survive a replay

Keep the journey result and defects in the verifier separate. If a changing roster broke the verifier, record the failure even if the journey later passed. Give the repair its own scoped task. Verify that a legitimate substitution passes and that an actual missing movement still fails.

## Report what happened

Under `## Notes` include exactly one line like this, or `Findings: []` if there were no defects or advisories. `verifier-failed` requires a defect. Keep the plain-language criterion evidence under `## Findings` in a verifier handoff.

```text
Findings: [{"id":"roster","claim":"A valid substitution fails","evidence":"Trace 7 rejects the substitute after move 2","result":{"kind":"revision","of":"run","ref":"<full commit>"},"criteria":["R1"],"severity":"defect","role":"verifier","tasks":["journey"]}]
```

Use a stable local `id` and the responsible role. Use `defect` for acceptance or verification failures and `advisory` for unrelated advice. A defect names the criteria it affects. An advisory that concerns none of them has `"criteria":[]`. `tasks` is optional. For files use `{"kind":"file","path":"<absolute path>","digest":"<SHA-256>"}`. For an external observation use `{"kind":"receipt","source":"<source>","observedAt":"<ISO timestamp with zone>"}`. Use the same subject for the correction. Keep sensitive evidence private.

`run.py complete` stores the unedited handoff. `quality.py check --findings '<JSON array>'` imports findings from a check, supplying its criteria and result when omitted. A failed check without that option records `failure` from its expectation and observation. Read `quality.py status <workspace>` for the original reports, disposition history, coverage and open IDs such as `review@1:roster` or `Q4:failure`. A recurrence gets its own source and `"recurs":"review@1:roster"`.

For a documented defect discovered later, run `quality.py report <workspace> --writer <you> --seen <token> --source review@1 --findings '<JSON array>'`. Use `Q4` for an existing check. Reimporting the same report has no effect. A different claim needs another ID. Refresh the token from `next` before each write.

## Block only on what this work broke

A defect needs something you can show: a failing run, a wrong result, or a statement the work made false. A suspicion is an `advisory`.

Run the failing check on the starting version too. If it fails there as well, the problem already existed. It is an `advisory`, and a follow-up rather than a reason to hold the work, unless:

- the work copies the problem or newly reaches it, or
- a frozen criterion requires it fixed.

When a verifier reports an old problem as a defect, get both runs before assigning a fix. If they show that this work is not at fault, triage with `reject`, cite both runs as `--contrary`, and record the follow-up. This is your call, not a question for the owner. Once every defect in that verdict is rejected, `next` offers the same check again on the unchanged work: name the rejected problem in its `retryScope`, sync and dispatch it. A fresh pass is still required, and each rerun counts toward the check's attempts. Never use this route for a problem you have not reproduced on the starting version.

## Change the model on the second review

Name the broken guarantee in the first defect, for example `"guarantee":"a confirmed start keeps its place"`. When another review breaks it, link the earlier finding with `recurs`, even if the task, symptom or revision changed. Use the same guarantee for parallel reports. Count one reviewer once across handoffs, checks and repeated imports. Producers cannot count as independent reviewers of their own work.

When `quality.recurrences` lists the finding, stop assigning case fixes. Revise the invariant, give a failing order and run a generator that varies the order and tests a violation. For `fix` or `investigate`, supply that evidence in `--basis` alongside `--task`:

```json
{"invariant":"Denial stops new work and preserves confirmed starts","counterexample":"Confirm A, deny starts, then observe A missing","negativeControl":{"generator":"Insert denial at each boundary between reserve, confirm and observe","expected":"Reject any new start after denial","observed":"All three forbidden starts refused"}}
```

Inspect the generator and its results. The recorder checks the shape and review identities, not whether the invariant is true. Another independent recurrence reopens an older repair assignment.

## Triage every open ID

Run `quality.py triage <workspace> --writer <you> --seen <token> --finding <ID> --disposition <action>` with the evidence below. If a model-only run has no quality record, run `quality.py freeze` first. A task link in the original report does not assign work.

- `fix` or `investigate`: add scoped work with observable acceptance checks, sync and freeze, then link `--task <name>`. Use the normal reservation and verification flow.
- `wait` or `defer`: give `--dependency`, `--party` and `--trigger`. For `defer`, also give `--basis` for excluding it from the current scope. Revisit on the trigger. A deferred defect still blocks acceptance.
- `limitation`: [link the original owner answer](intake.md) with `run.py link-ruling --purpose limitation` before citing `--decision D7` and explaining its `--basis`. The observed part must specify `purpose: limitation`, `scope` equal to this member workspace name and `finding` equal to the exact ID, such as `Q4:failure`. Siblings can have the same finding ID. A goal-wide or unrelated answer cannot waive it. The finding reopens if the source becomes unavailable, the ruling or source changes, or the affected criteria change. A limitation supplies no proof. Amend a changed requirement separately.
- `reject`: cite `--contrary` evidence that disproves the claim.
- `resolve`: first record a passing independent check of the corrected result with `--addresses <ID>` and all affected and repair criteria. For a verifier defect add distinct controls, for example `--control 'accept substitution' 'move 3 accepted' --control 'reject missing movement' 'missing move 3 detected'`. Inspect the observations yourself. Then cite `--proof Q9` in triage. Changed evidence reopens the finding.

Untriaged reports and unresolved defects block passing acceptance. A justified unrelated advisory does not. Old handoffs without structured reports are `legacy-unstructured`. A later independent check of the same result, producer attempts and affected criteria covers the earlier review. Stale evidence still needs review.

`legacy-coverage` counts uncovered contributions still needed by an open goal. It blocks acceptance and completion, but alone lets the lead end the turn without a watchdog wake. Use `quality.legacyReviews` to locate the originals before acceptance. Each unreported failure remains a separate `legacy-review` action: import it with `quality.py report --source <task>@<attempt>` and triage the finding. Leave the original handoffs and archived workers intact.
