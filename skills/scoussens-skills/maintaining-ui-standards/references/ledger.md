# The audit ledger

`$RUN/ledger.json` holds everything the report counts. `scripts/ui_audit.py check` validates it; `matrix` lists captures still missing; `summary` prints the counts the report uses.

```json
{
  "commit": "66a93c4",
  "document": "docs/ui/standards.md",
  "themes": ["light", "dark"],
  "viewports": ["1280x800", "390x844"],
  "pages": [
    {
      "id": "orders",
      "route": "/orders",
      "states": ["default", "empty"],
      "roles": ["member", "admin"],
      "captures": [
        {"state": "default", "role": "member", "theme": "light", "viewport": "1280x800",
         "file": "captures/orders__default__member__light__1280x800.png", "data": "real"}
      ]
    },
    {
      "id": "invite-accept",
      "route": "/invite/$token",
      "excluded": "Needs a mailed one-time token; the runbook has no way to mint one."
    },
    {
      "id": "billing",
      "route": "/billing",
      "states": ["default"],
      "roles": ["admin"],
      "mock_reason": "The payment provider has no local stub; page data is mocked from its test fixture.",
      "captures": []
    }
  ],
  "rules": [
    {
      "id": "W1",
      "source": "written",
      "text": "Links are foreground, never the brand colour.",
      "where": "docs/ui/standards.md:22",
      "method": "rendered",
      "measure": "Computed colour of every a[href] that is not a button, per capture.",
      "results": {
        "orders": {"status": "pass"},
        "billing": {"status": "breach", "evidence": "billing__default__admin__dark: 3 links rgb(220,38,38); src/billing.tsx:48"},
        "invite-accept": {"status": "n/a", "evidence": "Excluded page."}
      }
    }
  ],
  "rulings": [
    {"id": "R1", "quote": "Card actions go at the heading's right.", "source": "review comment on the orders card, 2026-11-02"}
  ],
  "proposals": [
    {
      "id": "P1",
      "wording": "A page's own actions are labelled buttons at the right of its heading.",
      "follow": ["src/orders.tsx:40", "src/people.tsx:22", "src/billing.tsx:31"],
      "break": ["src/order.tsx:61"],
      "enforce": {"kind": "component", "detail": "PageHead takes an actions list; lint flags icon-only menus outside row-actions.tsx."}
    }
  ],
  "bugs": [
    {"id": "B1", "what": "Bare /search shows an error", "cause": "src/search/query.ts:116 requires q"}
  ]
}
```

## Fields

- `themes` and `viewports` come from the settings. Every page that is not `excluded` needs one capture for each state × role × theme × viewport.
- `pages[].excluded` is a sentence saying why the page cannot be rendered. It removes the page from the capture matrix, not from the report.
- `captures[].file` is relative to the ledger's folder, or absolute. The checker fails when the file is missing.
- `captures[].data` is `real` or `mocked`. A `mocked` capture needs `mock_reason` on its page.
- `rules[].source` is `written` for a rule from the document. `method` is `lint`, `code`, `rendered`, or two joined with `+`. `measure` says exactly what was measured.
- `rules[].results` has one entry per page id, including excluded pages. `status` is `pass`, `breach` or `n/a`; `breach` and `n/a` need `evidence`.
- `proposals[].enforce.kind` is `component`, `lint` or `review`. `review` needs `detail` saying why no pattern can catch it.
- `rulings` are decisions the owner already made on a pattern, each with the exact `quote` and its `source` (the standards document, an ADR, a review comment, or what the caller passed in).
- `proposals[].ruling` names the ruling a proposal follows. Its wording states the ruling, `follow` and `break` still count every instance, and `break` is the size of the fix. No majority is needed.
- `proposals[].decision` is the question for the owner. Without a ruling, it is required when `follow` is not longer than `break`, or `follow` has fewer than three entries. With a ruling, it is allowed only beside `premise_changed`, which says what the count shows the ruling assumed wrongly.
- `bugs` are defects found on the way. They are not standards and do not count as breaches.
