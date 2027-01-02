# skills

A [skills.sh](https://www.skills.sh) pack — a collection of reusable skills for
AI coding agents — and a Claude Code plugin marketplace.

## Install

For product-specific routes, companion requirements, update behavior and limits,
read [installation and candidate packages](docs/installation.md). Use one route
per skill; copied skills and managed plugins can otherwise appear twice.

Install the [pack](https://www.skills.sh/docs/packs):

```bash
npx skills add https://skills.sh/p/LnXuSpHo8Jw01lUf
```

To install from this repository instead, bypassing the pack:

```bash
npx skills add nthplusio/skills
```

To install a single skill:

```bash
npx skills add nthplusio/skills --skill speak-clearly
```

## What's in here

<!-- Generated from SKILL.md by distribution:sync. -->

| Skill | Description |
| --- | --- |
| [`agent-handoff`](skills/scoussens-skills/agent-handoff/SKILL.md) | Writes actionable handoffs with a state-checking preflight, essential context, and dependency-ordered actions with completion criteria. Use only when explicitly asked to write a handoff, brief the next session, or package work for a subagent or person. Not for conversation summaries, status or standup updates, plans for unstarted work, commit messages, or PR descriptions. |
| [`auditing-business-rules`](skills/scoussens-skills/auditing-business-rules/SKILL.md) | Audits business-rule consistency, code conformance, and proposed changes against a versioned policy registry, with evidence and explicit gaps. Use when asked to audit business rules, assess a specification's policy impact, or review a code change against approved rules. Does not approve policy or claim unexamined code conforms. |
| [`auditing-ontology`](skills/scoussens-skills/auditing-ontology/SKILL.md) | Audits whether a codebase names, types and links its things consistently enough to answer "what caused this?", and ranks fixes by value against effort, each with file and line evidence. Use when asked to review a codebase for ontology, knowledge graph, shared vocabulary or root-cause improvements, when the same thing has different names or IDs in different places, when AI output is saved unchecked, or when nobody can trace an error to a deploy. Covers identity, loose strings, unvalidated model output, missing links between changes, errors and incidents, lookups that block saves, guesses stored as facts, unrecorded incident reasoning, and automation without approval. "Nothing worth changing" and "no graph needed" are normal results. Reads and reports only. Not for cataloguing business rules (use business-rules-catalogue), one bug (use following-playbooks), CI (use optimize-ci), or choosing an observability vendor. |
| [`business-rules-catalogue`](skills/scoussens-skills/business-rules-catalogue/SKILL.md) | Derives code-enforced business rules, has a second reader check them, and builds an explorer for business owners to review and export corrections. Use only when explicitly asked to catalogue business logic, find where it lives, or refresh the rules explorer. Not for explaining one function, reviewing a PR, or documenting an API. |
| [`chrome-extensions`](skills/scoussens-skills/chrome-extensions/SKILL.md) | Builds, debugs, and publishes Chrome extensions with Manifest V3 patterns, rules for the most common broken builds, chrome.* API references, and Chrome Web Store listing, permission-justification, and privacy-policy guidance. Use when creating or changing a Chrome or browser extension, manifest.json, content scripts, an extension service worker, popup, side panel, chrome.* APIs, declarativeNetRequest, omnibox, context menus, userScripts, DevTools panels, or tab capture, or when publishing to the Chrome Web Store, answering a review rejection, writing permission justifications, or drafting a privacy policy. Not for ordinary web pages; use modern-web-guidance for those. |
| [`configuring-skills`](skills/scoussens-skills/configuring-skills/SKILL.md) | Sets and checks the settings that skills in this pack read, such as PR review references, round defaults and ticket-policy pointers, in one committed repository file and one personal file that can target a repository. Use when setting up skills or code reviews for a repository, changing a skill's defaults, seeing where a setting comes from, or adding a settings section to a new skill. Not for running the skill being configured or for storing secrets. |
| [`consolidating-orchestration`](skills/scoussens-skills/consolidating-orchestration/SKILL.md) | Cleans up the repository when orchestration finishes. Use to condense a finished plan in place, record what shipped and what remains, and turn lasting decisions into linked architecture decision records (ADRs). Not for live progress reports, deciding open questions or deleting run state. |
| [`dashboard`](skills/scoussens-skills/dashboard/SKILL.md) | Renders a producer-owned status file as a self-contained HTML page for non-technical readers and refreshes it at the user's chosen destination. Use for a run dashboard, thread status page, subagent progress view, or a coordinating skill's report. The producer determines status; this skill renders the record rather than judging it. |
| [`decision-needed`](skills/scoussens-skills/decision-needed/SKILL.md) | Turns every question put to the user into a short decision card, ask and recommendation first, then why it is asked and options traced through an example, with evidence in a linked notes file. Records each in a ledger, shows it once, then counts open and blocking ones in one line. Use before sending any message that asks the user to choose, approve, or confirm, such as a reply ending in "Waiting on you", "still open", or "Reply in the form", an "I recommend X" that waits for a yes, a list of open decisions, a reminder of earlier asks, suggested replies that answer a choice, or a turn that ends waiting on input. Also use when the user asks "what are the open decisions", says they need more context to decide, or asks for the decisions skill. Once loaded, apply it to every later ask in the thread. Adds context to questionnaires, grilling interviews, decision queues, and multiple-choice dialogs without replacing them. Not for reversible choices the agent can make itself or updates that ask nothing. |
| [`decoding-communication`](skills/scoussens-skills/decoding-communication/SKILL.md) | Explains what a colleague meant in a message, transcript, or meeting turn, giving the point, who is asked to do what, what was decided, and what to check with them. Uses that person's private glossary and delivery profile when one exists. Use when asked "what does X mean here", "what is X asking for", "decode this", or "translate this message", to pull one person's asks out of a transcript, to correct an earlier decode, or to set up a glossary for a new person. Not for drafting in someone's voice, meeting minutes, an index of many meetings, or judging how well someone communicates. |
| [`defining-goals`](skills/scoussens-skills/defining-goals/SKILL.md) | Turns a request into a goal the owner approves before work starts. Researches the facts, plays the goal back as a story, interviews in short rounds, looks for ways the checks could pass and still disappoint, then shows one page with every assumption marked. Use when asked to define, set or scope a goal, pin down requirements or acceptance criteria, or agree what done means, and before orchestrating-work starts a run on a new goal. Not for choosing how a run is staffed, breaking an agreed goal into tasks, or a single decision inside work already under way. |
| [`designing-questionnaires`](skills/scoussens-skills/designing-questionnaires/SKILL.md) | Researches requirements, coordinates category research when needed, and reviews feedback through a concise questionnaire with a JSONL planning handoff. Can post owner-approved asks to a team chat channel (Microsoft Teams, Slack or another) and watch it for answers. Use when asked to collect team feedback on requirements, create a design questionnaire, apply responses and republish the same questionnaire, or post questionnaire asks to a channel and check it for replies. |
| [`explain-to`](skills/scoussens-skills/explain-to/SKILL.md) | Fits explanations to a named reader and resolves audience/output settings for caller skills, reusing known choices. Use to explain to a PM or customer, teach a concept, write an overview for someone outside the code, or revise an explanation that is too technical or vague. Not for one-line facts, commit messages, or change summaries for the developer who made the change. |
| [`following-playbooks`](skills/scoussens-skills/following-playbooks/SKILL.md) | The first step when asked to fix a bug (even with a suspected cause given), explain why something happens (even if nothing should change), refactor or remove duplication, make something faster, add a feature, prototype, match a design exactly or compare versions. That includes reports such as "it's broken", "rows go missing", "any idea why" and "what happened". Load it before reading the code, however small the task looks, because its checks catch wrong first guesses, missed sibling bugs and unproven results. Each playbook is one short page. Also use when independently verifying finished work, writing or opening a pull request, fixing a PR's conflicts, comments or failing checks, continuing where another session left off, when a brief names a playbook, or to add or improve one. Not for coordinating several agents (use orchestrating-work), reviewing pull requests, questions about what code does, or edits whose correctness is plain from the diff, such as a typo. |
| [`good-color-and-type`](skills/scoussens-skills/good-color-and-type/SKILL.md) | Design rules for color and typography in interfaces — one brand color plus neutrals, 60-30-10, a 50–900 scale, role-named tokens, states, dark mode, contrast, then type anatomy, spacing, a ratio type scale, weights, pairing and fine details, with one cheatsheet. Use when choosing or reviewing colors, a palette, brand or accent colors, dark mode, contrast or accessibility of text, design tokens, typography, fonts or font pairing, a type scale, font sizes, weights, line height, letter spacing, or line length, or when a UI looks flat, noisy, or hard to read. Not for writing the CSS itself; use good-css for that and modern-web-guidance for browser support. |
| [`harness-discovery`](skills/scoussens-skills/harness-discovery/SKILL.md) | Discovers agent capabilities and repository ticket conventions, saving sourced facts by harness and mapping each harness's own agents onto the pack's delegate and helper terms. Covers sessions, subagents, wake-ups, skills, instructions, questions, models, and HTML destinations. Use when pstack-sync, dashboard, or another caller needs discovery, when a saved evaluation is due, or for /harness-discovery. For one saved fact, read that field instead of starting a full survey. |
| [`maintaining-business-rules`](skills/scoussens-skills/maintaining-business-rules/SKILL.md) | Captures business decisions from conversations and documents into a versioned, owner-approved rule registry, preserving proposals, sources, and history. Use when explicitly asked to capture or maintain business rules, or when a project's enabled specification workflow calls for it. Do not monitor ordinary conversations, treat discovered code as approval, or execute rules at runtime. |
| [`maintaining-ui-standards`](skills/scoussens-skills/maintaining-ui-standards/SKILL.md) | Finds or creates a product's UI standards document, audits every page and shared component against it in the rendered UI and the code, finds the unwritten standards most of the UI already follows and proposes them in the document's own wording, then ends with a phased fix plan and the owner's decisions. Use when asked to audit UI consistency or conventions, check pages against a design system, DESIGN.md or UI guidelines, write down the UI rules a product follows, or keep a UI standards document current. Not for building or restyling one component (use good-css), choosing colours or type (use good-color-and-type), or browser support questions (use modern-web-guidance). |
| [`making-repos-agent-ready`](skills/scoussens-skills/making-repos-agent-ready/SKILL.md) | Assesses how well a repository supports AI coding agents, plans ranked fixes, and implements them with proven agent-neutral guardrails, one verify command, a lean AGENTS.md, a one-command setup and an evidence bundle for the owner to approve. Runs in Plan (report only), Assisted (owner picks fixes) or Auto mode. Use when asked to make a repo agent-ready or agent-friendly, audit agent readiness, set up AGENTS.md or CLAUDE.md, add agent guardrails, hooks or permissions, give agents a way to verify their own work, or find CLIs, credentials and services that look available to agents but fail in new sessions. Not for one failing check, a single CI redesign (use optimize-ci) or writing one ticket. |
| [`meeting-index`](skills/scoussens-skills/meeting-index/SKILL.md) | Indexes recorded meetings across a period into shared themes, a searchable ledger, decisions, owners, and risks. Reads Plaud or another recordings-and-notes source. Use only when explicitly asked to index meetings, recap recordings, or digest calls across a period or topic. Not for a single-meeting summary, one factual lookup, live note-taking, or minutes. |
| [`modern-web-guidance`](skills/scoussens-skills/modern-web-guidance/SKILL.md) | Searches Google Chrome's Modern Web Guidance for current HTML, CSS, and client-side JavaScript patterns, Baseline browser support, and fallbacks through a pinned offline CLI. Use before writing or changing web UI or browser code — dialogs, popovers, tables, forms, validation, autofill, dark mode, anchor positioning, container queries, view transitions, scroll-driven animations, accessibility, Core Web Vitals (LCP, INP, CLS), image loading, passkeys, HTML sanitization, web components, dates and time zones, built-in AI, or WebAssembly — including that code inside React, Vue, or other frameworks, or when asked to modernize legacy web code. Not for backend, SQL, API routes, CI, Docker, build or lint configuration, tests, or renames. |
| [`optimize-ci`](skills/scoussens-skills/optimize-ci/SKILL.md) | Evaluates, designs, and improves a repository's CI architecture for trustworthy feedback, runner cost, and maintainability while preserving merge and release contracts. Use when the user asks to audit or speed up CI, reduce CI cost, redesign a pipeline, or design CI for a repository without an existing pipeline. Supports GitHub Actions, GitLab CI, and other providers. Do not load for one failing build, one flaky test, or a narrow workflow syntax question. |
| [`orchestrating-work`](skills/scoussens-skills/orchestrating-work/SKILL.md) | Coordinates any assignment as a persistent lead, from one worker to many runs. Records goals, decisions, configured seats, evidence and worker closure across context resets. Use when explicitly asked to orchestrate work, fan out across agents or threads, or resume an existing orchestration. |
| [`picking-skills`](skills/scoussens-skills/picking-skills/SKILL.md) | Opens a reusable searchable skill picker and copies an exact-source loading instruction. Use for submitted /skills messages, a &lt;skill&gt; placeholder anywhere in a message, or requests to browse and choose skills. |
| [`pr-detail`](skills/scoussens-skills/pr-detail/SKILL.md) | Produces an HTML retrospective on one PR with its timeline, reviewer feedback and outcomes, and an evidence-based execution score. Use only for explicit requests about how a PR went, its review process, or why it took so long. Not for teaching the code, judging an open PR's merge readiness, or recapping a period of merged work. |
| [`pr-digest`](skills/scoussens-skills/pr-digest/SKILL.md) | Builds a themed HTML recap of PRs merged to a branch over a period, optionally including ready-for-review PRs, or an open-PR inventory including drafts with no time window. Use only for explicit requests for what shipped this week, a merged-PR digest, or what's open or in the backlog. Not for one-PR explanations or reviews, commit messages, or review-queue assessments or mutations. |
| [`pr-review-round`](skills/scoussens-skills/pr-review-round/SKILL.md) | Reviews every non-draft PR against a base branch, oldest first, with risk-scaled depth and findings verified at the current head. Judges each PR against the others too: supersession, duplicates, conflicts and work the base already landed. Asks for a work level: assess, review with or without approvals, minor fixes and base merges, or workers that bring failing PRs to approval. Writes, merges and dismissals stay within explicit authority. Use only when asked for a review round, queue triage, or to clear the review queue. Not for a single-PR review, a merged-work recap, or explaining a change. |
| [`pr-teacher`](skills/scoussens-skills/pr-teacher/SKILL.md) | Teaches one PR through an interactive HTML artifact with the problem, mechanism, changed-file map, operable example, and grounded self-check. Use only when asked to explain a specific PR, walk through its change, or quiz the reader on it. Not for a merged-period recap, a review verdict, or one narrow factual question about a diff. |
| [`pstack-sync`](skills/scoussens-skills/pstack-sync/SKILL.md) | Syncs pstack or another configured set from upstream, including skill and subagent dependencies, and replays harness adaptations. Use only when explicitly asked to sync, update, or install a managed set for this harness. Not for an unrelated single skill, a repository without a set file, or upstream content edits. Sync does not authorize publication or contribution. |
| [`release-brief`](skills/scoussens-skills/release-brief/SKILL.md) | Writes non-technical release briefs from verified production evidence, grouped by consequence and linked to tickets and PRs, as HTML or Markdown. Use only for explicit release-brief, board-update, or client/stakeholder shipped-work requests. Not for general recent-change recaps, changelogs, technical release notes, single-PR summaries, or commit messages. |
| [`speak-clearly`](skills/scoussens-skills/speak-clearly/SKILL.md) | Write human-facing prose in Google developer style — named actors, condition-first sentences, timeless tense, no filler. Use when drafting docs, READMEs, comments, commit messages, PR descriptions, error messages, or UI copy; when editing existing prose; or when asked to make writing clearer, tighten wording, or fix tone. |
| [`tracking-projects`](skills/scoussens-skills/tracking-projects/SKILL.md) | Keeps a project's running record of work done and remaining, with lanes, a Done table with checks and CI, and an overview visual that shows the owner decision queue from the repository's decisions ledger. Each decision gives the owner the question, recommendation, why it is asked, options, and what it holds up. Use when asked to start or update a project tracking document, a status record that worker threads report to, or an owner decision queue, or when an orchestrating skill or agent needs one. Not for one-off status replies, standups, or ticket edits. |
| [`triaging-meetings`](skills/scoussens-skills/triaging-meetings/SKILL.md) | Turns one meeting's action items, defects, requests, decisions and open questions into a researched, placed and deduplicated ticket plan, checked against existing tickets and the code, then files the approved plan in the repository's configured tracker and reads every write back. Use when asked to triage a meeting, file tickets or action items from a call, or turn meeting notes into work. Not for test sessions (use triaging-test-feedback), digests across many meetings (use meeting-index), or minutes. |
| [`triaging-test-feedback`](skills/scoussens-skills/triaging-test-feedback/SKILL.md) | Turns testing recordings and tester feedback into a prioritized, placed and deduplicated ticket plan, checked against existing tickets and the code the tester actually ran, then files the approved plan in the repository's configured tracker and reads every write back. Use when asked to triage a test session, audit tickets from a recording, or file tickets from tester feedback. Not for a meeting summary or for working a ticket. |
| [`visualize-spec`](skills/scoussens-skills/visualize-spec/SKILL.md) | Turn a spec into a throwaway HTML page — problem, outcome, workflow, pieces and seams, data layer, file layout, tests, and validation plan — themed to the repository and opened locally or published wherever the agent can, so a developer can check it delivers what they want. |
| [`work-proposal`](skills/scoussens-skills/work-proposal/SKILL.md) | Drafts two-page client plans and proposals that open with the one decision the reader has to make, with code-grounded effort, agreed commercial terms, and explicit unknowns, as HTML, PDF, or email-ready Markdown. Use when asked to scope and price work, quote a phase or epic, or write a client plan, proposal, SOW, or its cover email. Not for estimating one ticket, internal sprint planning, or timing a single change. Drafting does not authorize tracker edits, sending, or publication. |
| [`working-tickets`](skills/scoussens-skills/working-tickets/SKILL.md) | Maintains hosted or file-based tickets under repository policy throughout execution, including comments, status, title, body, and tags. Use when assigned a ticket, resuming one, or creating or picking one up to work on. For a parent or epic, plans and works every in-scope child in dependency order. Not for read-only lookups or drafting tickets the agent is not taking on. |
| [`writing-in-voice`](skills/scoussens-skills/writing-in-voice/SKILL.md) | Drafts and revises writing using a personal or project voice profile, learns from corrections, and formats for the destination. Use when asked to write in my voice, learn my writing style, remember a writing preference, or adapt a voice-led draft for email, Teams, Slack, text messages, documents, or public posts. Not a source of facts or permission to send. |

## Claude Code plugins

This repository is also a Claude Code plugin marketplace, named `nthplusio`.
Native integrations live in `plugins/`. `.claude-plugin/marketplace.json` lists
them and each of the 37 coding-agent skills as its own plugin, so you install
one skill such as `pr-teacher@nthplusio`. A skill plugin installs its required
companions, such as `explain-to`, with it. `npm run distribution:sync`
generates the skill entries. The root `nthplusio-coding-agent` collection is
for Codex only: claude.ai's marketplace sync skips a plugin at the repository
root because the native plugins' manifests sit below it. The
Amp-only `picking-skills` stays out of the Claude listing. The
OpenAI catalog excludes the native Claude mods. Source manifests reference
tracked canonical paths, never generated `dist/` files.
The pack builder also discovers marketplace plugins' bundled skills. Mark a
plugin-local skill with `metadata.internal: true` to exclude it from normal pack
discovery while keeping it available inside Claude Code.

```
/plugin marketplace add nthplusio/skills
/plugin install <plugin>@nthplusio
```

| Plugin | Description |
| --- | --- |
| [`context-statusline`](plugins/context-statusline/README.md) | A card above the prompt: the model, the context window in tapered colour bands, prompt cache warmth, and the git repo and branch, collapsing to fit any terminal width. |
| [`doorbell`](plugins/doorbell/README.md) | Directory-bound messaging through Doorbell's public MCP connection, with local execution authority, explicit leases, and bounded optional Stop continuation. |
| [`doorbell-grant`](plugins/doorbell-grant/README.md) | Approves doorbell's own read-only inbox calls at the permission check, so its background refresh works in auto mode. Installed with doorbell. |
| `<skill>` | One plugin per skill in the collection, named after the skill and described by its `SKILL.md`. |

To add a plugin, put it in `plugins/<name>/` with its
`.claude-plugin/plugin.json`, add an entry to `.claude-plugin/marketplace.json`,
and check both with `claude plugin validate .` and
`claude plugin validate plugins/<name>`.

## Amp skill picker

With `picking-skills` installed, send `/skills` in Amp web chat to show the
live picker inside the conversation. Send `/skills code review` to prefill a
search, or ask **Show the skill picker**. Search filters as you type across
names, descriptions, and source paths. Choose a skill, click **Copy**,
then paste into Amp and add your task. **Details** reveals the full description,
exact source, and prepared request; search and Copy stay visible in small windows.

The optional [Amp plugin](plugins/amp-skill-picker/README.md) adds
**Skills: Open picker** to the command palette. It launches the same picker
without an agent turn and presents a native dialog with an **Open skill
picker** link. It also detects submitted `/skills` and `<skill>` requests in
code. Publish the plugin separately to your Amp User or Workspace Plugins
repository; installing the skill does not install the plugin.

To keep your task with the selection, put a literal `<skill>` anywhere in your
message, for example: `Use <skill> to tighten the wording in README.md.` Send
it to request the picker and defer the task. Choose a skill and
click **Copy**. The result keeps your message, replaces every `<skill>`
with the same selected name, and prepends the exact-source loading instruction.
Paste the completed message into Amp and send it. No skill body is included.

The picker is a bundled page served by one supervised service per orb/project.
Opening the page or clicking **Refresh** reads a fresh `amp skills list --json`
inventory. Filtering runs in the browser; typing does not invoke the agent.
The launcher reuses a healthy service and returns only a portal link, keeping
HTML and the skill list out of the conversation. Without the plugin, the agent
interprets `/skills` and `<skill>` after submission. With it, a hook prepares
the request and instructs the agent to embed the same portal and wait, without
showing a dialog first. Both chat routes take an agent turn; waiting still
relies on agent instructions. Clients without inline portals can open the
portal link. Neither route provides main-textbox autocomplete. Nothing edits
the textbox or sends automatically.
If clipboard access is blocked, the page selects the text for manual copying.
Each saved task has its own opaque link and expires after 24 hours. Portal
access follows the thread's permissions; keep the portal private.

This checkout links the skill into `.agents/skills/`. The launcher, server, and
page ship together; they need an Amp Linux orb, Node.js 22+, and `flock`, not a
custom plugin or npm install. Its tests run with `npm run test:skills`.

For cross-orb use, publish the whole package as top-level `picking-skills/` in
your Amp User or Workspace Skills repository (`amp skills repositories` lists
destinations). Publishing requires approval; a local `--global` install does
not distribute across orbs. New threads load published skills automatically;
reload skills in an existing thread. Every orb discovers its own inventory and
source directories rather than sharing another orb's paths or portal URL.

## Layout

The skills CLI discovers skills by convention — there is no manifest to
maintain for CLI discovery. The [distribution catalog](distribution/catalog.json)
records reviewed bundle membership, activation, companions and mode requirements;
`npm run distribution:sync` generates host metadata and the skill index above.
The CLI walks the `skills/` container directory up to three levels deep
looking for `SKILL.md`, and a shallower `SKILL.md` shadows any nested beneath
it.

```
skills/
  <skill-name>/
    SKILL.md        required — frontmatter + instructions
    references/     optional — detail loaded on demand
    scripts/        optional — executable helpers
```

Flat (`skills/<name>/`) and categorised (`skills/<category>/<name>/`) layouts
are both supported.

## Coordinating work

`orchestrating-work` runs a large goal across several agents. A lead agent
plans the work, gives every delegated task a named model and effort from the
`orchestrate` settings, launches workers and verifiers with the harness's own
agent tools, and checks the integrated result once. Its recorder,
`scripts/run.py`, keeps the run in `.orchestrate/<slug>/` (`plan.json`,
`state.json`, `decision-weights.json`, `briefs/`, `handoffs/`), refuses a task with no named model or
no brief, and enforces the configured limits on workers open at once, total
launches in a run, retries and depth. A finished worker counts as open until
the lead closes it, which the lead does on its own unless the plan says to ask
the owner first. It launches nothing itself, so a task it shows
as running is one the lead dispatched: the lead inspects each running agent
and records what it saw, and an agent found idle with no handoff is listed as
stalled. The skill loads only when invoked by name. A new goal starts with
`defining-goals`, which researches and interviews until the owner approves one page of checks,
exclusions and stop rules; the recorder starts no run on a new goal without that approval.
Then comes one message of setup questions: how much the lead decides alone, which models workers use, how
many may be open at once, and what may leave the workspace. Saved settings are
the recommended answers, and answers change that run only. Its design
and the evidence behind it are in
[docs/plans/orchestrator-skill-design.md](docs/plans/orchestrator-skill-design.md).

It leans on other skills in the pack: `configuring-skills` for its settings,
`harness-discovery` for how the harness launches and wakes agents,
`tracking-projects` for the owner's record, `dashboard` for the status page,
`decision-needed` for questions to the owner, `agent-handoff` for long briefs,
`following-playbooks` for the method a worker uses on a bug fix, refactor, pull request or
other known kind of work, `working-tickets` for tickets named in the goal, and `pr-review-round` for the
pull request that comes out.

`pstack-sync` used to install and adapt Cursor's `orchestrate` plugin as its
`orchestrate` set, with an Amp runtime adapter and an `orchestrate-bridge`
plugin. That set is retired, and `orchestrating-work` is the pack's one
coordinator. If you installed the set, delete the `orchestrate` skill folder
and `.nthplusio-skills/pstack-sync/sets/orchestrate/` from your skills
directory, and remove the `orchestrate-bridge` plugin. The workflow reference
that the `pstack` set installs into `poteto-mode` now sends multi-agent runs to
`orchestrating-work`.

The `dashboard` skill draws one page from a status file that follows its
contract (`dashboard/references/status-contract.md`), so the same page serves
an orchestrated run, a task with subagents, or a thread with child threads.
`harness-discovery` records what the running harness can do, keyed by harness
name, for `pstack-sync`, `dashboard` and any skill that publishes HTML. Name
`/harness-discovery` to refresh facts; `pstack-sync` loads discovery itself.

Earlier versions of this pack shipped `orchestration-setup` and
`orchestration-run`, a coordinator of ticket-owned threads with its own
`orchestration.json` and run records. They are retired; delete the two skill
folders from your skills directory. `harness-discovery` was named
`orchestration-discovery` before that; there is no alias for either.

`configuring-reviews` is retired too: `configuring-skills` sets review settings
in the `review` and `tracker` sections of `.nthplusio-skills/config.json`.
Delete an installed `configuring-reviews` folder, because an old copy still
writes `.nthplusio-skills/review.json`, which stops every review round until
`pr-review-round/scripts/review_config.py migrate` moves it.

`npm run test:skills` runs every skill's `evals/test_*.py`, including
`harness-discovery`'s state tests and the `dashboard` renderer tests.

### Saved state

The discovery and sync skills keep their saved state in `.nthplusio-skills/`
at the root of the repository they work in. One script, `state.py` in
`harness-discovery`, checks it and resolves a harness from it.

This repository's [review settings](.nthplusio-skills/config.json), the `review` and `tracker` sections of its skills config, extend the portable defaults with [skill-portability checks](docs/review/skill-portability.md) and follow the [local requirements policy](docs/agents/issue-tracker.md). Reviewer execution uses available, authorized capabilities; the settings do not select a mandatory harness or grant external-write permission.

`writing-in-voice` defaults to personal profiles at
`~/.config/agents/voices/default.md`, outside project and shared skill repositories.
An explicitly declared project voice can live at `.agents/voice/profile.md`
in the consuming project, never in this reusable skill repository. Local-only
users manage backup and Git tracking; fresh machines and orbs need restoration.
For cross-session durability, users can opt into a separate, unshared personal
`remembering-my-voice` package in their User Skills repository. Its published
profile takes precedence over the local default; confirmed updates require
explicit or recorded standing authorization to push. See
[hosted personal profiles](skills/scoussens-skills/writing-in-voice/references/hosted-profile.md).
The reusable skill ships only generic instructions, a versioned questionnaire,
formatting references, and synthetic evaluation cases.

| File | Written by | Read by | In Git |
| --- | --- | --- | --- |
| `discovery.json` | `harness-discovery` | Every skill that needs harness facts | Yes, sanitized |
| `harness-discovery/registry/<slug>.json` (in the pack, not in `.nthplusio-skills/`) | `harness-discovery` `export` | `harness-discovery` `seed`, which copies it into `discovery.json` and checks its fingerprint | Yes; one shared entry per harness |
| `pstack-sync/manifest.json`, `transform.json`, `LICENSE-*`, `harness/<slug>.md` | `pstack-sync` | `pstack-sync` | Yes |
| `decisions.json`, with a notes file per decision in `decisions/<id>.md`, and `decisions.json.bak`, `decisions.json.tmp` and the rendered `decisions.md` and `decisions-notes.md` beside it | Any skill that asks the owner, through `decision-needed`'s `scripts/decisions.py`; the agent writes the notes files | `decision-needed`, for the one-line count of open and blocking decisions; `orchestrating-work`'s run recorder, which holds a task that an open ask blocks as `<rootSlug>/<task>`; and `tracking-projects`, whose record and overview page take their decisions from it. None keeps a list of its own | Yes, `decisions.json` and the notes files, committed with the work they belong to; the backup, scratch file and the two rendered pages are ignored |

```bash
python3 <skill>/scripts/state.py check
python3 <skill>/scripts/state.py resolve --harness amp
```

A harness is named by its discovered key, such as `Claude Code`, by that key's
slug, `claude-code`, or by a name its entry lists under `aliases`.

Earlier versions kept this state in `.orchestration/`. `harness-discovery`
runs `state.py migrate` before it reads anything. It moves `discovery.json`,
upgrades it when its schema is older, refuses to overwrite a conflicting file,
and leaves the retired skills' `config.json` and run folders where they are,
listed in its summary under `left`, for you to delete.

Skills read the file through `harness_facts.py`, which refuses a version it does
not know and finds a harness by key, slug or alias. `harness-discovery` owns it;
`orchestrating-work` and `pstack-sync` carry copies that its tests compare.

To change a saved file's shape, bump `SCHEMA_VERSION` in `harness_facts.py` and
the template's `schema_version`, copy `harness_facts.py` over its copies, add one
upgrade step to `UPGRADES` in `state.py`, and add a fixture of the old shape under
`harness-discovery/evals/fixtures/<legacy folder without its dot>/`. To move
the files, add the old folder to `LEGACY_DIRS`. The migration test migrates
every fixture and checks the result.

## Adding a skill

```bash
mkdir -p skills/my-new-skill
$EDITOR skills/my-new-skill/SKILL.md
npm run validate
npm run check:builder
```

`SKILL.md` requires two frontmatter fields:

```yaml
---
name: my-new-skill
description: What it does. Use when <trigger>, <trigger>, or <trigger>.
---
```

- `name` — lowercase-with-hyphens, and **must match the directory name**.
- `description` — the only text an agent sees before deciding to load the
  skill, at most 1024 characters. See
  [writing good descriptions](docs/writing-good-descriptions.md).

Other fields follow the [Agent Skills specification](https://agentskills.io/specification):
`license`, `compatibility`, `metadata` with string values, and `allowed-tools`.
The pack uses two extensions that strict validators reject:

- `disable-model-invocation: true` keeps a skill out of Claude Code's automatic
  loading, so it runs only when invoked by name. Generated Codex sidecars carry
  the matching `allow_implicit_invocation: false` policy. Strict standalone
  exports exclude these manual-only workflows rather than dropping the policy.
- A skill whose output can take more than one form, or serve more than one
  reader, can delegate settings to `explain-to`. Reuse settled choices and ask
  only consequential unresolved questions; delivery audience and publishing
  permission remain separate. The questionnaire also has self-contained intake.
  The catalog distinguishes required companions from optional helpers.
- `metadata.needs` lists, comma-separated, the harness capabilities a skill
  reads from `discovery.json`, as dotted paths into one harness entry of
  `harness-discovery/assets/discovery.template.json` (for example
  `artifacts, skills.load`). The validator rejects a path the template does
  not have, so the capability vocabulary has one home.
- `metadata.internal: true` hides a plugin-bundled skill from pack discovery. The
  skills CLI checks for the boolean, so do not quote it.

A skill installs as one directory. Link only to files inside it; copy a file
another skill owns rather than linking across, and add a test that the copies
match.

## Validation

Run `npm run verify` for the validator, distribution contracts and every skill's Python tests. Each run prints a new JSON path under `git rev-parse --git-path verification`. CI saves the same file as the `verification-<attempt>` workflow artifact. Check `passed`, `clean`, `commit` and the skipped tests before citing a run. A dirty tree or different commit needs a fresh run.

Verification runs suites concurrently and distributes the recorder's independent test classes across workers. Each CLI command runs in its own process. On Linux, a suite can list scripts in `FORK_COMMANDS` if their imports and parser setup are independent of the arguments, environment and workspace. The runner forks a clean process before parsing each request. It falls back to a normal launch for changed sources, timeouts and unsupported I/O. Cold-start replay still starts new interpreters. The recorder uses a temporary, hash-checked bytecode cache.

CI splits the same work across jobs. `--part=rest` runs everything except the recorder's suite, and `--part=2/3` runs the second of three shards of that suite. `scripts/merge-verification.mjs` joins their reports in the required `validate` job. It fails unless every part passed on the same commit, each recorder test ran in exactly one shard, and none was skipped. The recorder's upgrade tests need the full Git history and skip in a shallow clone.

Use `npm run verify -- --serial` to compare with the original suite order and uncached script launches.

```bash
npm ci --ignore-scripts
npm run validate
npm run test:distribution
npm run build:distribution
npm run check:host-manifests
npm run check:installed
```

These are deterministic metadata, archive and installed-file checks, not
target-product acceptance. `python3 scripts/trial.py` compares a changed skill with the last version on small
real tasks. `npm run eval:agents -- --list` enumerates scenarios;
the [agent evaluation adapter](distribution/agent-evaluation.md) requires actual
runner evidence and reports missing execution honestly. `npm run test:browser`
explicitly runs the explorer, questionnaire and project overview browser cases
and fails without its browser.

The pack builder fails *quietly*: it skips invalid `SKILL.md` files and omits
binary or over-2 MB files without reporting an error, so a broken pack still
installs — just with skills missing. The validator turns those silent omissions
into a non-zero exit, and runs in CI on every push and pull request.

It checks:

- frontmatter parses as YAML, using the same parser the builder uses
- `name` and `description` exist, are strings, and `name` matches its directory
- the Agent Skills limits: `name` up to 64 characters, `description` up to 1024,
  `compatibility` up to 500, and no fields beyond the specification and the
  two extensions above
- relative Markdown links resolve and stay inside the skill directory
- `evals/evals.json` matches its skill and gives every eval a prompt, an
  expected output, assertions, and input files that exist
- no file exceeds 2 MB
- no binary files are committed inside a skill

It warns when `SKILL.md` passes 500 lines or a reference file passes 300 lines
without a `Contents` heading. Skills bundled in `plugins/*/skills/` get the same
checks.

### The private-terms check

```bash
npm run check:private
```

Skills here are installed into other repositories, so no tracked file may name
an employer, client, person, private repository, or private tracker prefix. The
patterns themselves are private, so they never live in this repository. The
check reads one case-insensitive regular expression per line from the
untracked `.private-terms` file, or from the `PRIVATE_TERMS` repository secret
in CI. It reports matches by file, line, and pattern number, never the pattern.
With no patterns configured, it warns and passes.

### The builder-agreement check

```bash
npm run check:builder
```

The validator *encodes* the builder's rules, and encoded rules drift. This
check encodes nothing: it runs the real skills.sh CLI against the checkout and
asserts it finds every skill the repository contains, so it cannot fall out of
step by construction. When the two disagree, it prints the file, the builder's
own reason, and what the gap costs:

```
✗ the builder skipped .../meeting-index/SKILL.md
    YAML parse error: Nested mappings are not allowed in compact mappings at line 2, column 14:
✗ "meeting-index" exists in this repo but the builder did not find it
✗ the builder reported 2 skill(s); this repository contains 3
```

It reaches the network and runs `skills@latest`, so an upstream change can fail
the build without anything here changing. That is the point — upstream changing
the rules is worth being told about — but it is why CI runs it as its own job,
separate from the hermetic validator, so the two failures are never confused.

The validator has one dependency, `yaml`, and that is deliberate. Frontmatter
must be parsed with the parser the builder uses, because a reimplementation
drifts and the drift is silent. A hand-rolled reader here once accepted a
description containing `": "` — which YAML reads as a nested mapping — and
reported three valid skills while the pack shipped two.

### The upstream-pins check

```bash
npm run check:upstream-pins
```

`modern-web-guidance` pins an exact CLI release and passes a `--skill-version`.
The CLI compares that value with the `skill-version.txt` it ships, and tells
agents to press the user for an upgrade when the skill is older. This check
downloads the pinned release and requires the two values to match. Its
hermetic half, in `npm run test:distribution`, requires every command in the
skill to use the same pin and skill version. To resync from upstream, change
both values together and run both checks.

### Descriptions cannot contain `": "`

A colon followed by a space makes an unquoted YAML value ambiguous with a
nested mapping, and the whole skill is dropped. Introduce a list of trigger
phrases with an em dash instead:

```yaml
# Breaks the skill, silently
description: Load this when the user asks for an index: "index my meetings".

# Correct
description: Load this when the user asks for an index — "index my meetings".
```

## Licence

[MIT](LICENSE)
