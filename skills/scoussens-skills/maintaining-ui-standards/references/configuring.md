# Configuring UI standards

`configuring-skills` reads this file when it sets up the `ui_standards` section.

**Discover first.** Look for the standards document (a pointer in `AGENTS.md`, `DESIGN.md`, `docs/ui/`, `docs/design*/`, a design-system README), lint configurations with UI rules (semgrep, ESLint, Stylelint), the generated route tree or router config, the themes the token files define, and a local-run or integration-test guide. Propose each as the answer.

**Ask what discovery cannot settle:**

- Which document governs, when two candidates exist or one looks like a draft.
- How to run the product with real data and sessions, when no guide exists. Record the answer as a repository Markdown file and point `runbook` at it; never store a secret or a command with credentials in it.
- Which viewports matter, when the product is not a responsive web app.

Put these in the repository file, which teammates share. Do not create the standards document during setup; the audit offers that.
