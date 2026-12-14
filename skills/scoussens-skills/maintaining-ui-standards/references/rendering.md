# Rendering every page with real data

## Run the real stack

Start from what the repository already does to run itself: the `runbook` setting, the README's local setup, `docker compose` files, and the integration or end-to-end test setup. Integration tests are usually the shortest path, because they already start a disposable database and the server without external providers.

- **Database.** Start a disposable one in a container and run the product's migrations against it.
- **Data.** Seed through the product's own commands, API routes or the factory functions its tests call. Make the data realistic: more rows than one page holds, a long name, an empty list, an item in each status the UI distinguishes. Write the seed script to the run folder, not the repository.
- **External services.** Use the loopback stubs or test doubles the tests use. A page that needs a provider with no stub is rendered with its data mocked from the test fixtures, and its `mock_reason` says which provider.

## Sign in without external providers

Most products sign sessions with a secret the server reads from its environment. Find where the tests make a session, such as a helper that seals a cookie or a test login route, and reuse it with your own disposable secret. Make one session per role the inventory names. Check each by loading one page and confirming it is not refused.

Never use real customer credentials or production secrets, and never add a login bypass to the product.

## Themes

Find how the product picks its theme: a `prefers-color-scheme` media query, an attribute or class on `<html>`, or a stored preference read at startup. Set it the same way a person would. With Playwright, `colorScheme` emulates the media query and `addInitScript` can set a stored preference before the app boots. With agent-browser, set the stored preference and reload. Check one capture per theme before capturing everything; a theme that did not apply produces two identical sets. Confirm the theme from the computed background colour of the page, not from the attribute: a surface can carry the dark attribute and still render light. When it does, look for a document that says so before calling it a breach.

## Capture

Build the harness from the repository's own browser-test setup when it has one; it already knows how to start the app. Name each file `<page>__<state>__<role>__<theme>__<viewport>.png` so the ledger and the files line up. For each capture:

1. Open the route as the role, wait for the page's main heading and for fonts.
2. Save a viewport screenshot (what is above the fold) and, on desktop, a full-page one.
3. Run every rendered probe and save its result beside the screenshot as JSON.
4. Record console errors and failed requests; a page that errored is a bug, not a pass.

Run `ui_audit.py matrix` to get the list of captures still missing, and feed it to the harness.

After each run, list every capture's main heading and final URL, grouped by page and role, and read the list. A capture of the wrong page passes every probe: a dev server can serve the signed-out document for a signed-in route, a redirect can land on sign-in, and an error page has a heading too. Fix the harness, not the ledger, and capture again.

## Probes

A probe is a function the harness runs in the page that returns data, so a rendered rule is measured the same way on every page. Write one per rendered rule. Keep each small and return numbers, not judgements:

```js
// Rule: the page's state and main action are visible without scrolling.
() => {
  const heading = document.querySelector("main h1")
  const action = document.querySelector("main [data-primary-action], main button[type=submit]")
  const box = (el) => el && el.getBoundingClientRect()
  return { viewport: innerHeight, heading: box(heading)?.bottom ?? null, action: box(action)?.bottom ?? null }
}
```

Decide the threshold from the rule, apply it to every result, and write `pass`, `breach` or `n/a` into the ledger. Report the measured values for breaches. Other useful probes: computed colour of links and badges, horizontal overflow (`document.documentElement.scrollWidth > innerWidth`), the number of columns in each table, the number of numbers in a summary row, and whether a control's accessible name is empty.
