# Specialist roles

Add only the roles the goal needs. Use an ordinary worker with the right skill for a bounded task, or a helper for a check you can use this turn. Add a mandate when someone needs to carry a responsibility across tasks or conversations.

Put each selected object in the plan’s `mandates` array. On the worker task, set `mandate` to its `role`, for example `"mandate": "verification-engineer"`. Give the task its own `seat`, `seatReason` and boundaries. Follow [specialist intake](intake.md#assign-the-responsibility-not-a-permanent-worker) to assign or replace the specialist.

## Verification engineer

Use a verification engineer when several workers depend on the same unreliable check or need a new way to test a requirement. Limit the task’s `pathsAllowed` to the checks and fixtures. An ordinary worker can add a regression test alongside a fix.

Before any repair, the engineer reproduces the failure and classifies it:

- If the product breaks the requirement, send the reproducer to the product worker. Leave product code alone.
- If the check measures the wrong behavior, repair the check and show it still catches a real failure. Run it against both a known faulty result and a correct one.
- If the environment lacks an input or capability, report what is missing and rerun once it is available.

If the cause is unclear, report the evidence as inconclusive. A separate verifier gives the [independent verdict](quality.md#evidence).

```json
{
  "role": "verification-engineer",
  "seat": "worker_judgment",
  "scope": "Build and repair the invoice rounding checks. Leave product code unchanged.",
  "contribution": "Classify each failure as product, check or environment before repairing a check.",
  "discussion": "Show the lead which invoice and expected total distinguish the causes.",
  "independence": "Hand the checks to a different verifier for the verdict.",
  "end": "The repaired check rejects the known faulty build that rounds 12.506 to 12.50 and passes the build that returns 12.51."
}
```

## Design partner

Use a design partner when the owner wants to work through related choices in a separate conversation. An ordinary worker can compare options for a single question the lead will present.

The partner acknowledges each request there and immediately forwards its reference, revision, scope and requested outcome to the lead. Then group related proposals into batches. For each item include the owner’s exact words, a link to the original message, what would change and any conflicting ruling IDs. Only the lead [verifies each original, records it and routes the request](intake.md#reconcile-each-conversation-and-route-once). A batch grants no permission to implement or release.

```json
{
  "role": "design-partner",
  "seat": "worker_judgment",
  "scope": "Discuss draft recovery with the owner in the design conversation.",
  "contribution": "Send the lead a batch with exact words, message link and revision, proposed change and conflicting rulings for each choice.",
  "discussion": "Compare restoring a draft automatically with asking first.",
  "independence": "Propose only. Leave verification of originals and all recording to the lead.",
  "end": "The owner has received the lead’s disposition for each choice."
}
```

Example batch item: `https://example.invalid/messages/17`, revision 2, goal scope. Owner: “Ask before restoring a draft.” Proposed change: offer **Restore** or **Not now** when reopening. This conflicts with D4, which requires automatic restoration. Ask the lead to reconcile D4 before changing the flow.

## Release operator

Use a release operator when one worker must keep track of a restricted upload through confirmation. An ordinary worker can prepare the package. Only the owner can authorize release. The lead checks the grant and [records and settles the effect](lifecycle.md#each-effect-runs-once-intent-check-execute-settle). The role grants no authority.

```json
{
  "role": "release-operator",
  "seat": "worker",
  "scope": "Upload the package from revision 0123456789abcdef0123456789abcdef01234567 to the beta channel only.",
  "contribution": "Match the package to the revision. Once the lead verifies the owner’s grant and checks the effect, upload once and inspect the destination.",
  "discussion": "Report the receipt ID or uncertainty to the lead. Keep secrets and logs private.",
  "independence": "Never authorize release or retry an uncertain upload.",
  "end": "Return the matching receipt or report the upload as unresolved. Leave an uncertain effect open for the lead to reconcile."
}
```

## Scarce machines

Put machine requirements in the task’s [fit](lifecycle.md#check-the-assignment-before-sending-work). Needing a particular machine never justifies a stronger seat. Before starting, name one worker responsible for the machine, check free space against the build and scratch requirements, and agree with the owner which outputs may be deleted. Follow [the cleanup rules](lifecycle.md#free-only-attributable-space) before deleting anything.
