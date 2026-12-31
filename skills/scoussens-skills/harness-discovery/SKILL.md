---
name: harness-discovery
description: >-
  Discovers agent capabilities and repository ticket conventions, saving
  sourced facts by harness and mapping each harness's own agents onto the
  pack's delegate and helper terms. Covers sessions, subagents, wake-ups, skills,
  instructions, questions, models, and HTML destinations. Use when pstack-sync,
  dashboard, or another caller needs discovery, when a saved evaluation is due,
  or for /harness-discovery. For one saved fact, read that field instead of
  starting a full survey.
---

# Harness discovery

Save observed facts for any skill that needs them: `pstack-sync`, `dashboard`,
and skills that publish HTML. A caller loaded this skill, or the user named
`/harness-discovery`. Discovery describes what works; each caller decides what
to use. Do not start the caller's work from here.

## Choose the lookup scope

For one needed fact, read the relevant saved field or inspect the session's
tool inventory and documentation. Return the observation, source, and limits
to the caller without running migration, seeding, or a full survey. If no
durable record is needed, keep this lookup session-local; it needs neither
Python nor filesystem access. Ordinary chat needs no discovery at all.

For durable orchestration, sync, or an explicitly requested repository survey,
follow steps 1–3 using Python and writable repository storage. A stale saved
fact requires reinspection of what the caller relies on, not an upstream PR.
Capability lookup, local registry maintenance, contribution, installation,
sync, and publication have distinct authority. Discovery authorizes none of
the latter operations. Offer a sanitized contribution only when requested;
exporting into a source checkout, committing, pushing, and opening a PR each
must stay within the user's authorized scope.

## 1. Identify the harness and read saved discovery

Saved state lives in `<repository root>/.nthplusio-skills/`. First run
`python3 <this skill's folder>/scripts/state.py migrate`, which moves state saved
by earlier versions of these skills there, so a new entry never lands beside an
old file. A caller working in another repository,
such as pstack-sync in its skills repository, names that repository, and every
command below then takes `--root <that repository>`.
Identify the current harness's canonical product name from system context,
tool inventory, CLI version/help, or authoritative documentation. Use that exact
name as the `harnesses` key, for example `Amp` or `Claude Code`. A model name,
owner label, or execution host is not the harness name. The key's slug is the
key lowercased with each run of other characters turned into one hyphen
(`Claude Code` becomes `claude-code`). Callers may name a harness by either, so
two keys must not share a slug. A product that goes by more than one name keeps
one key and lists its other names under `aliases`; every command that takes
`--harness` accepts an alias. When this session's product name is an alias of a
saved or registry entry, use that entry and its key.

Then seed from the **registry**, the shared facts this skill ships in
`registry/<slug>.json`, one file per harness, and ask whether the saved entry
needs a new evaluation:

```bash
python3 <this skill's folder>/scripts/state.py seed --harness '<discovered name>'
python3 <this skill's folder>/scripts/state.py due --harness '<discovered name>'
```

`seed` copies the registry entry when the repository has none and keeps an
entry it already has. Seeding is not an evaluation: the entry keeps the time
its author observed it. When there is no registry entry, `seed` fails and `due`
reports `missing`.

The first line `due` prints decides how much of step 2 you do.

- `current`: the entry maps this harness's agents, was evaluated inside the
  harness within the age limit, and its fingerprint has not changed. Reuse it.
  Inspect only the fields its `limitations` say were not exercised, and the
  repository conventions, which are never in the registry.
- `due`: each following line gives one reason. For `missing`, `aged`,
  `changed` or `unexercised`, inspect every field in step 2 from inside this
  harness and save the local report. For `unmapped`, `compaction` or both
  alone, fill `terms`, `compaction` or both, and keep the rest. An entry saved
  before the `compaction` facts existed is due for them.

The age limit is the `discovery.max_age_days` setting, 30 days unless the
repository or the user set another value; 0 turns the age rule off. Change it
with `configuring-skills`. A fingerprint that cannot run is not a reason; the
age rule covers a harness whose tools changed without moving its fingerprint.
Neither result requires contribution to the shipped registry.

Reuse the saved key when it names this product. Record execution context separately.
If identity remains ambiguous after inspection, report the missing identity fact
and hold the entry rather than guessing from the model. Inspect other harnesses
only in their actual environments. Preserve their saved entries.

**Done when** the repository path, discovered harness name, execution context,
the `due` result, and existing observations are known.

## 2. Inspect capabilities and repository conventions

A **delegate** is an independently addressable conversation or process that
can receive an assignment and be revisited. A **helper** performs bounded work
within an assignment. Classify tools by behavior, even if the harness calls
both sessions or subagents.

Delegate and helper are this pack's terms; "owner" means only the person the
work serves. Callers plan in them and read `terms` to learn what this harness
calls each one. Under `terms.delegate` and
`terms.helper`, list every kind of agent this session can start or address:

- `native`: the harness's own name for it, such as thread, teammate, subagent
  or background agent. A native kind appears once, under the term its behavior
  fits.
- `tool`: the tool, command or API that starts it.
- `model` and `effort`: `true` when the launcher can choose it for that agent,
  `false` when the agent runs on the launcher's own, `null` when not
  established.
- `workspace`: `shared` when it works in the launcher's checkout, `isolated`
  when it has its own, `selectable` when the launcher picks, else `unknown`.
- `completion` (optional): how the launcher learns the agent finished. `each`
  when every agent's result reaches the launcher by itself, so it can act on
  one while the others run; `together` when results arrive only once every
  agent started with it has finished, or the call holds the launcher; `pull`
  when nothing arrives and the launcher must check.
- `follow_up` (optional): `true` when it can be messaged again and keeps what
  it has read.
- `launch` (optional): what starts it. `tool` for a tool the session can call,
  `shell` for a command, `api` for an API or SDK that needs a credential,
  `user` when only the user can.
- `notes` (optional): what a caller must know before choosing this kind.

A term the harness cannot serve keeps an empty list. `delegate_term` and
`helper_term` name the kind a caller should reach for first under each term.

Use read-only tool inventories, schemas, CLI help, and authoritative docs.
Read repository guidance, issue templates, tracker configuration, and representative
tickets when accessible. Record established sources and layouts, not preferences.
An absent convention is a discovery result, not permission to adopt a default.

Fill [`assets/discovery.template.json`](assets/discovery.template.json).
Each harness entry records the observation time, inspected sources, and:

- Delegates. Describe launch, inspect, message, collect, close/archive, and resume.
  Record shared, isolated, or selectable workspaces. Distinguish passive state
  and conversation reads from operations that wake delegates or request reports.
  Describe pending user-input visibility, human-only gates, whether messages
  answer or queue, and direct conversation links or navigation by handle.
- Helpers. Describe invocation, collection, caller blocking, and follow-up, and
  whether a helper can be held to read-only (`readonly`). Record whether the
  harness has named subagent definitions with their own instructions and how
  one is dispatched (`definitions`), or `null` with how a generic helper is
  pointed at a definition file instead. Record the verified
  concurrent-invocation mechanism and its limits. A blocking
  batch may overlap helper calls while still holding the coordinator. Blocking
  alone establishes neither concurrency nor independent ownership.
- Monitoring. Describe notification coverage and lifetime, bounded waits with
  timeout arguments and caller behavior, and wake after the coordinator yields.
  Name the forge events a subscription can deliver (pushes, check results,
  reviews, review requests, merge-queue moves) and what it is scoped by, such
  as one pull request or a repository, and how to remove it.
  Distinguish native notifications from delegate-authored status messages. Keep
  inspection separate from completion collection. Record any authorization
  requirement and whether monitoring requires an active turn or manual resume.
- Skills. Describe loading and instruction propagation, where project and
  personal skills live (`locations`), how a running session picks up a
  changed skill (`reload`), and which frontmatter keys the harness reads and
  what any extra key such as `mode` means to it (`frontmatter`). Shared skill choices belong to setup, including any
  baseline required by repository/user guidance.
- Instructions. Name the files the harness loads into every session, user-wide
  (`instructions.user`) and per project (`instructions.project`).
- Compaction (`compaction`). What a compaction of the agent's context keeps,
  and how instructions come back. Seven facts, so that a skill can declare
  `compaction.skills`, `compaction.restore` or another in `metadata.needs` and
  read it before a long run. Each is `null` when nobody looked, else an object
  with `text`, `basis` and `source`. `basis` is `exercised` when you saw it in a
  session of this harness whose context was compacted, and `documented` when you
  read it. Name the pages or the observation in `source`, and say when a fact
  rests on one compaction. A fact the documentation does not cover is an object
  whose `text` says "not documented"; `null` means not looked at, and `due`
  keeps asking.
  - `summary`: who writes it, what it keeps, and whether the user or a setting
    can steer it.
  - `skills`: whether the text of a skill loaded before the compaction is still
    in context, and if only part, which part (the most recent skills, the first
    tokens of each, a budget).
  - `guidance`: which guidance files are still in context, and which are
    delivered again. Separate the repository root, the user's own files, and
    files in a subdirectory that arrive when a tool first touches it.
  - `context_event`, `summary_event` and `nearest_event`: each adds `name` and
    `configured`, both `null` when the harness has no such event. `context_event`
    runs at or after a compaction and puts text in the context; say what its
    output does and any size cap. `summary_event` runs before one and changes
    what the summary keeps. When no event fires at a compaction, `nearest_event`
    is the closest, such as one that fires on every user message or after each
    tool call; say what it can add and how a handler could tell a compaction
    happened. `configured` names the file or setting that registers it.
  - `restore`: what the agent does by hand to get a skill's full text back, and
    what stays missing.

  In the documentation, look for the page on the context window or compaction,
  the skills page's account of what happens to a loaded skill, the guidance
  files page, and the hooks or plugin-events reference (the event list, matcher
  values such as a compaction source, and each event's output fields). Staff
  answers on a forum or in a changelog count as `documented`; name them as such,
  because they can predate the current build. Documentation seldom says which
  guidance files return or whether a skill is truncated. Only a compacted
  session shows that, so you cannot learn it by reading: after a compaction your
  own session did, compare what you loaded before (each skill, each guidance
  file, a subdirectory file) with what is in context now, and record the
  difference as `exercised`. Do not compact a session someone depends on to fill
  a field, and call one compaction one observation.
- Questions. Describe the structured question tool, its limits, and when it may
  be used (`ask_user`), or `null` when questions go in the reply.
- Models. Describe how to run a helper or delegate on a named model
  (`models.select`) and how to list the names this session accepts
  (`models.list`).
- Evidence. Describe file transfer and retention before a delegate is closed. A message
  or commit ID does not transfer files between isolated environments. In
  `adapter`, name the separate adapter the harness ships to supply a
  conversation's original messages, or `null` when it ships none.
- Artifacts. List usable destinations, update operations, audiences, and optional
  native comment/message interaction. Local HTML can be an option. In a remote
  environment, describe its supported user preview or portal. Use `null` for
  unavailable interaction. Record `auto_refresh` as a sourced description of
  supported embedded full-page reloads that retrieve updates from the same URL,
  or `null` when unavailable. Note embedding and caching limits, and record
  frame limits a page must work around, such as blocked clipboard writes or
  external fonts. Copyable questions need no messaging bridge.

Store operation descriptions with important arguments, not executable commands
to run from JSON. An inspected unavailable operation is `null` with a limitation.
A missing field is undiscovered and requires inspection. Preserve relevant existing
observations and update facts that are missing or contradicted. Record uncertainty
in limitations rather than representing an unverified feature as supported.

Discovery may write its repository report. It grants no permission to launch
probe delegates, publish artifacts, create schedules/subscriptions, or mutate trackers.
Keep credentials, private receipts, chosen storage paths, shared-action approvals,
run cadence, and current ticket assignments out of discovery.

**Done when** each capability has a sourced description or explicit limitation,
and repository ticket conventions or their absence are recorded.

## 3. Save and validate observations

Merge only the current harness entry and changed repository facts into the saved
report. Preserve unrelated entries and user edits. Keep the report in the repository
so later setup can reuse it. Sanitize private context and paths before saving.
`stamp` (below) records the observation time from the clock, and refuses an
entry with a `compaction` fact still `null`. For reused
observations, preserve their recorded time. A date from conversation context is
not a measured observation time.
For an authorized registry contribution, `state.py export --harness '<name>'`
produces the shared entry. It must hold only harness facts: no repository URL,
local path, or team choice. `export` scrubs the repository path; inspect and
remove the rest before any separately authorized push or pull request.

Run:

```bash
python3 <this skill's folder>/scripts/state.py check discovery
python3 <this skill's folder>/scripts/state.py resolve --harness '<discovered name>'
```

The checker validates the observation format, not live tool execution. The second
command prints the entry a caller reads, with its key and slug, and `adapters`:
the files installed skills ship for this harness, such as
`<skill>/references/<slug>.md`. `state.py adapters` lists, for each skill that
ships such files, the known harnesses it has none for. Report those to the
caller as gaps; they are not failures.

When you inspected the fields from inside this harness in this session, record
the evaluation:

```bash
python3 <this skill's folder>/scripts/state.py stamp --harness '<discovered name>'
```

It sets `observed_at` to now, `basis` to `observed`, and the fingerprint to the
value the harness reports now, so `due` answers `current` until the age limit
passes or the tools change. Do not stamp an entry you only read. An entry
written from documentation for a harness you are not running in takes
`"basis": "documentation"` instead, and `due` keeps asking until a session in
that harness evaluates it.

`discovery.json` belongs in Git, so every session and every harness reads the
same facts. `check` prints a `NOTE` when Git does not track it. Tell the user,
and add it to a commit only within the authority you have.
Report the discovered name, saved path, and material limitations. When called
by another skill, return those facts to it without starting its work yourself.

**Done when** saved discovery passes the checker and matches the inspected sources.
