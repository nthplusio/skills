# Rename saved keys to the glossary's terms

Status: Accepted

## Context

The pack used "owner" for four things: the person who grants authority, a kind of agent a harness can start, the agent holding a task, and whoever picks up leftover work. It also used "outcome" for both an intended part of a goal and the record of what a run delivered, "continuation" for both a new run and a lead's turn going on, and `worker` for both the agent holding a task and a seat. `GLOSSARY.md` now gives each meaning one word. The old words are keys in files other repositories have already saved: `discovery.json` schema 1, dashboard and orchestration status records schema 2, orchestration settings, and consolidated plans.

## Considered options

- **Keep the saved keys and explain them in prose.** No migration is needed, but every reader of a saved file still sees `owner` meaning an agent next to the owner decision queue, and new skills copy the old keys.
- **Rename the keys, bump each schema and upgrade older files.** Saved files then use the words the skills and the owner use.

## Decision

Rename the keys to the glossary's terms and raise each schema's version. Every reader upgrades older files through the path it already has: `state.py migrate` steps for discovery, the renderer's list of accepted versions for status records, and the settings resolver for configuration, which reads the old seat and watchdog keys and tells the owner what to rename. Rename the `continuation-check` command to `stop-check` in the same change and remove the old name.

## Consequences

A repository runs `state.py migrate` once after upgrading the pack. Skills from before the rename cannot read files the new ones write. A consolidated plan keeps its old `orchestration-outcome` marker until it is next consolidated, so the checker accepts both markers.
