# Configuring triage

`configuring-skills` reads this file when it sets up the `triage` section and the `tracker` keys triage uses.

**Discover first.** Read the repository's tracker policy files and recent tickets. Propose the intake parents from existing open umbrella tickets for defects and suggestions, the teams that own recent bug tickets, and the labels already in use. Do not create a parent, team or label during setup.

**Ask what discovery cannot settle:**

- The intake parents, if no open umbrella ticket is obvious. Each is optional: leave it unset when the team files that kind flat, and its tickets go to the top of the project.
- The placement rules. Put them in a repository Markdown file, such as `docs/agents/triage-placement.md`, and point `placement` at it. Cover which parents may take children (never a done one), how tester words map to priority, and which team owns which area.
- For each test environment, how to find the exact build it runs and who can look it up. A description is enough, such as "the System Health page, Build tab". Never store a command.
- Whether tickets should carry screenshots as attachments or links. Set `triage.evidence.frames` and `tracker.capabilities.attachment` to match what the tracker can do.
- `tracker.create`: the status and assignee a filed ticket takes when the plan leaves them open. Read each configured team's statuses from the tracker first; when a team lacks the default status, give it its own under `tracker.create.teams.<team>`. Never assume every team has the same statuses.

Put the repository's shared choices in the repository file. A personal preference, such as stricter `writes: never` while trying the skill, goes in the personal file.
