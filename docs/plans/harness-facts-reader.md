# Every skill reads harness facts the same way

## Problem

Four skills besides `harness-discovery` parsed `.nthplusio-skills/discovery.json` with their own code. Given the same files on throwaway repositories, they disagreed:

| Reader | Older version | Newer, unknown version | Harness asked for by its alias |
| --- | --- | --- | --- |
| `state.py resolve` | Refuses, says to migrate | Refuses | Finds it |
| Recorder, agent list | Refuses, says to migrate | Accepts it | Finds it |
| Recorder, hook report | Reads it | Accepts it | Not looked up by name |
| `pstack-sync` | Reads part of it | Accepts it | Finds nothing |
| `decisions.py` | Reads it | Refuses | Not looked up by name |

The shipped Cursor entry also answers to "Grok Build", so `pstack-sync` found no facts under a name the pack promises to accept.

## Design

`harness-discovery/scripts/harness_facts.py` owns the version check and the name lookup:

```python
load(root)              # the saved facts, None when there are none, or a ValueError that says what to run
find(harnesses, name)   # the saved key for a key, slug or alias, or None
```

`state.py` imports it. `orchestrating-work` and `pstack-sync` carry copies, because each skill installs alone.

## Acceptance criteria

- [x] `state.py`, the recorder and `pstack-sync` find a harness by key, slug and alias.
- [x] They refuse an older, newer, unversioned or broken file and say what to run.
- [x] The recovery card still appears with such a file, and says why the hook facts are missing.
- [x] A test fails when a copy differs from its owner.

## How to verify

`npm run verify`. `harness-discovery/evals/test_harness_facts.py` gives every reader the same files and must fail on the old readers.

## Decisions

The owner agreed to all of these on 27 December 2026.

| Decision | Alternative rejected |
| --- | --- |
| Refuse an older file and name the migrate command, as ADR 0005 does | Upgrade while reading, which puts the upgrade code in every copy |
| Refuse an unknown version | Accept it, where a renamed field silently reads as missing |
| Let the recovery card appear and give the reason | Refuse, which leaves a lead unable to resume |
| Leave `decisions.py` its own check, which never looks up a harness by name and is tested against the current version | Add the file to five more skills |
