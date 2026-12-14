---
name: maintaining-ui-standards
description: >-
  Finds or creates a product's UI standards document, audits every page and
  shared component against it in the rendered UI and the code, finds the
  unwritten standards most of the UI already follows and proposes them in the
  document's own wording, then ends with a phased fix plan and the owner's
  decisions. Use when asked to audit UI consistency or conventions, check pages
  against a design system, DESIGN.md or UI guidelines, write down the UI rules
  a product follows, or keep a UI standards document current. Not for
  building or restyling one component (use good-css), choosing colours or type
  (use good-color-and-type), or browser support questions (use
  modern-web-guidance).
---

# Maintain UI standards

A product's UI standards are the rules every page follows: which component carries which job, where actions go, what colour means, how navigation and tables behave. This skill keeps one written home for them and measures the product against it. It never changes product source. The only repository file it writes is the standards document, and only after the owner approves the exact wording.

An audit is only as wide as what it rendered. Three shortcuts have made past audits wrong, and the ledger checker in step 4 refuses each one:

- **Mocked data.** Fixture responses show the states someone thought to write. Real data shows long names, empty lists, many rows and the states nobody planned. Render against a running server with seeded data. Use mocks only for a page the real stack cannot reach, and name the reason on that page.
- **Skipped themes and pages.** Every shipped theme, every viewport and every page counts, including signed-out and public pages. A page is excluded only with a written reason, and the report repeats it.
- **A rule checked on a sample.** "Holds on the pages checked closely" is not a result. Each rule gets a measurement, and the measurement runs on every page in the inventory.

## 0. Read the settings

```bash
python3 <this skill>/scripts/skills_config.py get ui_standards --declaration <this skill>/config/ui_standards.section.json --root <repository>
```

The section names the standards `document`, the `lint` configurations that enforce it, a `runbook` for running the product with real data, the `routes` file, and the `themes` and `viewports` every page must work at. When `document` or `runbook` is missing, find candidates (step 1) and offer `configuring-skills` to record them; its guide for this section is [references/configuring.md](references/configuring.md). Do not stop the audit for a missing setting you can discover.

Keep the run folder outside the repository, at `${XDG_STATE_HOME:-~/.local/state}/ui-standards/<repository>/<commit>/`, and call it `$RUN`. Record the commit you audit; every file:line in the report refers to it.

## 1. Find the standards document, or start one

Look in this order: the `document` setting, a pointer in `AGENTS.md`, `CLAUDE.md` or `README.md`, then `DESIGN.md`, `docs/ui/`, `docs/design*/`, a design-system package's README, and Storybook docs pages. Use a file only after confirming it is current and governs the product you are auditing; a draft, proposal or migration plan describes future intent. Read every file it links for UI rules, such as a copy guide, and the lint configurations that enforce it.

Write the document's rules into `$RUN/ledger.json` as `written` rules, one per checkable statement, each with its source line. Split a paragraph that states three rules into three. Keep the document's wording.

Collect the rulings the owner has already made on a pattern the document does not state yet: in ADRs and decision records, review comments, the tracker, and whatever the caller passes in, such as "the owner said this button should move to the card's heading". Record each in the ledger's `rulings` with the owner's exact words and where they came from. A ruling outranks any count in step 5.

When no document exists, start one from [references/document-template.md](references/document-template.md). Fill it only with rules the code already states (token files, primitive components, lint rules, component comments that say "every page does X") and the proposals the owner approves in step 6. A new document goes in on a branch, with the owner's yes.

## 2. Build the inventory and render it

List every route or screen from the `routes` file, plus each tab, view and dialog a route opens by URL, and every role that sees a different version of it (signed out, each member role, each staff or admin grant). Include public and signed-out pages. Write each as a page in the ledger with its states and roles; the ledger format is in [references/ledger.md](references/ledger.md).

Run the product the way its `runbook`, README or integration tests do: real server, real database with seeded data, real sessions. Seed through the product's own commands or the functions its tests use, so the data has the shapes production has. Read [references/rendering.md](references/rendering.md) for how to get sessions without external sign-in, set the theme, and capture every page. When the real stack cannot run at all, say so before rendering anything, render against mocks, and mark every capture `mocked`; the report then opens with that limit.

Capture every page × state × role × theme × viewport. `python3 <this skill>/scripts/ui_audit.py matrix $RUN/ledger.json` prints the captures still missing; run it until it prints nothing. Look at the captures yourself; a capture nobody looked at proves nothing.

## 3. Measure every written rule on every page

For each written rule, choose one measurement before you look for breaches:

- **lint**: the repository's own lint rule. Run it, then rerun with suppressions disabled and list each suppression with its stated reason. Count the suppression comments in the source too; a comment that hides no finding is stale, and the report names it.
- **code**: a search or a small script over the source, such as "every `<table>` header with numbers uses the numeric alignment".
- **rendered**: a probe that runs in the browser on every capture and returns a number or a yes, such as the main action's bottom edge in pixels at 1280 × 800, or the computed colour of every link. [references/rendering.md](references/rendering.md) has the probe pattern.

Record a result for every page: `pass`, `breach` with evidence (file:line, or capture plus the probed value), or `n/a` with why the rule does not apply there. A rule about a component counts each page that renders it. Judge colour, contrast and type with `good-color-and-type`, CSS technique with `good-css` when it is installed, and browser support with `modern-web-guidance`; cite those skills' rules only where the product's document adopts them, and otherwise record the point as a proposal (step 4) or leave it out.

Carry over the proof gate: a breach needs the rule (the contract), proof that the cited code reaches the page (the runtime path through imports, props, resolved tokens or the capture), and one correction the evidence determines. A difference that needs product intent to fix is a decision, not a breach. A broken route, wrong data or failed action is a bug: list it separately with its cause, outside the standards.

## 4. Check the ledger

```bash
python3 <this skill>/scripts/ui_audit.py check $RUN/ledger.json
```

It fails on a page without every theme × viewport capture for each of its roles and states, a capture file that does not exist, mocked data without a reason, a rule without a result for every page, a breach or `n/a` without evidence, a proposal whose evidence does not support it, and a decision that reopens an owner's ruling without saying what premise changed. Fix the ledger or the work until it passes. Its counts are the only counts you report; `ui_audit.py summary $RUN/ledger.json` prints them.

## 5. Find the unwritten standards

Inventory every instance of each recurring UI decision across the whole app, not a sample: where page, card, row and dialog actions sit and in what order, how destructive actions look and where they go, back links, empty states, loading and error states, list search and paging, numeric alignment, setting rows, icon use, and anything the product repeats that the document does not mention. A subagent can classify instances from source while you check renders; give it the decision list and ask for file:line per instance.

A pattern is a candidate standard when it is the clear majority. Record it as a proposal with:

- **wording**, written as the document writes its rules: same voice, same component names, same sentence length;
- **follow**, every instance that follows it, as file:line or page;
- **break**, every instance that does not, as file:line or page;
- **enforce**, either a shared component that makes the rule the easy path (name the existing component to extend, or the new one and its consumers) or a lint rule in the repository's existing lint tool (name what it matches and what it would flag today). Use `review` only when no pattern can catch it, and say why.

When the split is close (follow is not more than break, or fewer than three follow), the checker requires a `decision` on the proposal: the owner chooses, and the report says the count is split.

When a ruling covers the pattern, the pattern is decided, whatever the majority. Write the proposal in the ruling's direction with `ruling` set, count every instance as usual, and report the `break` list as the size of the fix, with the ruling quoted. Before counting, sort the instances by what each control is (an action on the whole item, a form's submit, a control for one row inside it, a link onward), and count against the ruling only the kind it is about; a raw majority that mixes kinds says nothing about the ruling. Raise a decision only when the count shows the ruling rested on a wrong premise, such as a split it assumed that does not exist; then set `premise_changed`, quote the ruling, and say what changed. The checker refuses a decision on a ruled proposal without it.

## 6. Vet, then report

Before reporting, reopen every cited line at the audited commit and try to falsify each breach and proposal. Delete it when the code differs from the citation, the rule does not govern that property, the difference is deliberate (a comment, an ADR, a suppression with a reason), or another entry describes the same root problem.

Write the report as a document the owner can come back to, in this order:

1. The answer in two sentences: how much of the written standard holds, where the breaches cluster, how many unwritten standards are proposed.
2. How it was checked: commit, data source, pages, roles, themes, viewports, capture count, and every excluded page or mocked capture with its reason.
3. Written standards: one row per rule with its measurement, how many pages breach it, and the source locations that cause those breaches. One shared file can breach a rule on every page; count it once as a cause and say how many pages it reaches.
4. Proposed standards, each as a block quote in the document's wording, then follow, break and enforce. A ruled standard quotes the ruling and gives `break` as the size of the fix.
5. Bugs found on the way, outside the standards.
6. Decisions for the owner. Load `decision-needed` and write each as its card.
7. The fix plan in phases. Phase 1 writes the approved proposals into the document and fixes the breaches the owner reported or that block reading a page. Later phases each group breaches by shared cause (one component, one token, one layout) so each phase lands and is checked alone. Each phase names its files, what to rerun to check it, and which decision it waits on. Size phases that need server work separately.

When the owner is not an engineer, load `explain-to` for the opening and the decisions. Embed the captures that show each headline breach, light and dark side by side where theme matters.

## 7. Maintain

After the owner decides, write the approved proposals into the document in its wording, add the lint rules the plan names, each with a fixture that shows it catching a real breach, and point the document at the shared component. When a fix phase lands, rerun steps 2 to 4 for the pages it touched, update the ledger, and update the report in place so it shows the current state. When a page or a rule is added, add it to the inventory and measure it on every page; the checker fails until you do.
