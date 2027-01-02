# The record and the report

## The record

One JSON file in a scratch directory outside the repository. The example is invented. Take every name, path and search from the codebase you are auditing.

```json
{
  "schema_version": 1,
  "commit": "<full commit hash>",
  "question": "When an order fails, can we find the change that caused it?",
  "verdict": "fix",
  "areas": [
    {"id": "identity", "status": "finding", "basis": "Orders and billing key the customer differently"},
    {"id": "model-output", "status": "not-applicable", "basis": "No model client in the manifests or imports"}
  ],
  "findings": [
    {
      "id": "F1",
      "area": "identity",
      "also": [],
      "claim": "Billing finds the customer by email and orders find it by ID.",
      "harm": "A customer who changes their email loses their invoices.",
      "evidence": [
        {"file": "src/billing.py", "line": 41, "quote": "find_by_email(event[\"email\"])"},
        {"file": "src/orders.py", "line": 12, "quote": "customer_id"},
        {"searched": "rg -n 'billing_customer' src", "result": "no matches"}
      ],
      "checked": "No mapping table in the schema; the email column is editable at src/profile.py:30.",
      "value": "high",
      "effort": "medium",
      "first_step": "Add billing_customer_id to customers and fill it on the next webhook.",
      "after": []
    }
  ],
  "graph": {"recommended": false, "reason": "One store, and every question is a two-table join once F1 is fixed."}
}
```

- `areas` lists all eight, once each. An area has the status `finding` exactly when a finding names it in `area` or `also`. Use `also` when one fix covers more than one area.
- `evidence` needs at least one file and line. `identity` and `vocabulary`, in `area` or `also`, need two different places, because the finding is a disagreement. Write `file` from the repository root, without `./` or `..`. `quote` is text from that one line at the commit, copied exactly, and long enough to recognize: eight characters, or the whole line when it is shorter. In a private file, cite the nearest heading or key that gives nothing away, and copy nothing else from it. Use `searched` with `result` to show that something is absent, and give a command that the reader can run again.
- `checked` says what could have made the finding wrong and what you saw.
- `after` lists the findings to fix first.
- `findings` holds five at most, all of medium or high value. The rest belong in the report's list of things left alone.
- `verdict` is `no-change`, `fix` or `graph-trial`. `no-change` allows no findings.
- When `graph.recommended` is true, give `question`, `asked_in`, `relations` (three or more, or `"unknown"`), `sources` (three or more), `joins` (what was tried, or why it would fail) and `owner`. No identity finding may be open.

`python3 <this skill>/scripts/findings.py check <record.json> --root <repository>` checks the shape and every citation, and prints the findings in rank order: value first, then effort, with each finding after the ones it depends on. Equal findings follow their IDs, so number first the one whose harm the owner would meet first.

## The report

Write for someone who will decide what to do this week. Use the codebase's own names for things.

1. **The answer** to the owner's question first, then the one change to make first, in two or three sentences. Mention a graph here only when the owner asked about one or the verdict is `graph-trial`. Name any point where the trail leaves this codebase.
2. **Findings**, numbered in the checker's order. Give each one:
   - what is wrong and what it costs, in plain words
   - the evidence as `file:line`
   - value and effort
   - the smallest first step, and a fuller fix only when there is a real one
3. **Areas checked.** Give each unknown area a line that names who could settle it. Put the clear and not-applicable ones together on one line.
4. **Looked at and left alone**: candidates you dropped, with the reason, one line each. This saves the next reader from raising them again.
5. **Limits**: the commit, what you did not read, and that nothing was run.

Leave the count of findings out of the headline. A short report with one fix the owner makes is a better result than ten they ignore, so aim for under 700 words. When the verdict is `no-change`, sections 1, 3 and 5 are the whole report.
