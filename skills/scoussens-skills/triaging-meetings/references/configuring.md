# Configuring meeting triage

`configuring-skills` reads this file when it sets up the `meetings` section and the `tracker` keys this skill uses.

**Discover first.** Read the repository's tracker policy files and recent tickets. Propose intake parents from existing open umbrella tickets, the teams that own recent tickets, and tracker users from recent assignees. Do not create a parent, team, label or user during setup.

**Ask what discovery cannot settle:**

- The intake parents for action items, defects and requests, if no open umbrella ticket is obvious. Each is optional: leave it unset when the team files that kind flat, and its tickets go to the top of the project. A defects or suggestions parent does not take action items.
- The placement rules. Put them in a repository Markdown file and point `placement` at it. Cover which parents may take children (never a done one), which action items deserve a ticket (for example, only ones with an owner), and which team owns which area.
- `attendees`: the tracker user for each regular attendee. A personal file is a good home when the list differs by person.
- `tracker.create`: the status and assignee a filed ticket takes when the plan leaves them open. Read each team's statuses from the tracker first, and set `tracker.create.teams.<team>` where a team lacks the default.

Put the repository's shared choices in the repository file. A personal preference, such as `writes: never` while trying the skill, goes in the personal file.
