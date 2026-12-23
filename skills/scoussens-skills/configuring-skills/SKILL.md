---
name: configuring-skills
description: >-
  Sets and checks the settings that skills in this pack read, such as PR review
  references, round defaults and ticket-policy pointers, in one committed
  repository file and one personal file that can target a repository. Use when
  setting up skills or code reviews for a repository, changing a skill's
  defaults, seeing where a setting comes from, or adding a settings section to a
  new skill. Not for running the skill being configured or for storing secrets.
---

# Configure skills

Every skill in this pack reads its settings through one resolver, so a choice is made once and every skill sees it. This skill owns the resolver, the file format and the shared `tracker` section. It knows the format, not the sections: each skill declares its own.

## The files

| Scope | Path | In Git |
| --- | --- | --- |
| Repository | `<repository>/.nthplusio-skills/config.json` | Yes |
| Personal | `$NTHPLUSIO_SKILLS_CONFIG`, else `~/.config/nthplusio-skills/config.json` | No |

Both files have the same shape. The personal file adds `repositories`, a list of entries that apply to one repository:

```json
{
  "schema_version": 1,
  "sections": {"review": {"execution": {"reviewers": "serial"}}},
  "repositories": [
    {"match": {"remote": "github.com/nthplusio/skills"}, "sections": {"review": {"round": {"level": "assess"}}}}
  ]
}
```

The resolver applies four layers, lowest first: the skill's declared defaults, personal `sections`, the repository file, then each personal entry whose `match` fits the repository. Objects merge key by key. A string, number, boolean or list replaces the lower value whole. `null` removes the lower values and restores the declared default.

For a declaration with `repositoryOnly: true`, only defaults and the repository file apply. Skip the layer question for these sections. For example, everyone must use the same decisions ledger and publication policy.

Match an entry by `remote`, which the resolver compares as `host/owner/name` in lower case. Use `path` only on a machine where checkouts have stable, distinct paths; every orb clones to the same path. An entry with both needs both to match.

`.nthplusio-skills/` holds other files with other owners. `discovery.json` holds observed facts and belongs to `harness-discovery`. `pstack-sync/` holds install state. Neither is configuration; do not copy their contents into `config.json`.

## Steps

1. **Find the declarations.** Each configurable skill ships `config/<section>.section.json`. Collect them from the installed skills the user wants to configure. When a declaration names a `guide`, read that file in the owning skill's folder and follow it for that section; it says what to discover and ask beyond the declared questions. For reviews, the `review` declaration ships in `pr-review-round`. A section in a file with no declaration at hand belongs to a skill this machine lacks; report it and leave it alone.
2. **Show the current state.** Run `python3 <this skill>/scripts/skills_config.py check --declaration <file> [--declaration <file> ...] --root <repository>`, then `get <section> --declaration <file>` for each section in scope. Show each value with its `sources` layer, name every key in `personal_overrides`, and offer to rename each key in `renamed` from its old name to the new one.
3. **Ask.** Ask only the declarations' `question`s that have no answer yet, or that the user wants to change. Lead with a recommended answer from what the repository already has, such as an existing tracker policy file. For each answer, ask which layer takes it: the repository file, which teammates share, a personal default, or a personal entry for this repository. Reuse answers given earlier in the conversation.
4. **Write after a yes.** Show the diff of each file. Write only after the user confirms. Then run `check` again; a non-zero exit names the bad value in one line.
5. **Hand off.** When `get` lists `uncommitted` files, the repository settings work only in this checkout. Name them and offer a pull request that commits them. Opening it needs the user's yes.

The personal file is lost with an orb. To keep it, the user can store a copy in their User Skills repository and restore it to the personal path at the start of a session. Offer this only when asked or when the personal file is new.

## Rules

- **No secrets in either file.** Name a secret instead, such as `{"env": "LINEAR_API_KEY"}` or the harness connection a skill uses. The resolver rejects values that look like tokens and non-empty values under keys ending in `token`, `secret`, `password` or `api_key`. That check is a backstop, not the control.
- **Shape here, meaning in the skill.** The resolver checks types, allowed values, unknown keys, that no key contains a dot, and that file paths exist inside the repository. A rule that ties two keys together lives in the owning skill's code.
- **Policy prose stays in Markdown.** Put a value inline only when a script or skill branches on it. Otherwise point to the file that owns the rule, with a key the declaration marks `"file": true`.

## Adding a section to a skill

Ship `config/<section>.section.json` in the skill's folder:

```json
{
  "section": "triage",
  "version": 1,
  "properties": {
    "intake": {"type": "object", "question": "Which parent ticket takes defects, and which takes suggestions?",
               "properties": {"defect": {"type": "string"}, "suggestion": {"type": "string"}}},
    "placement": {"type": "array", "items": {"type": "string", "file": true}, "default": []}
  }
}
```

Add `"guide": "references/<file>.md"` beside `version` when a section needs interview guidance beyond its questions; the path is from the skill's folder. `check` fails when it is missing; `get` does not, so a broken guide never stops a skill reading its settings. Inside `properties`, a declaration may use only `type` (`object`, `array`, `string`, `boolean`, `integer`), `enum`, `default`, `properties`, `additionalProperties`, `items`, `file`, `question` and `renamedFrom`. Name the section after the skill, or a shorter name no other skill uses. Add optional keys without a version bump; bump `version` for a breaking change and have the skill refuse the older shape with the command that fixes it. To rename a key, give the new key `"renamedFrom": "<old key>"`: `get` reads a value saved under the old name as the new key and lists it in `renamed`, so the skill can tell the user what to rename. A layer that sets both names is an error. Run setup again to rewrite the file under the new names.

Mark a section that several skills read with `"shared": true`, as `tracker` is. A skill's `get` then leaves out top-level keys its copy does not declare and lists them in `ignored`, so adding a key never stops an older consumer; `check` still rejects them, so setup catches a typo. Add a key to a shared section only in this skill's copy, then copy it out.

A skill installs alone, so it carries identical copies of `scripts/skills_config.py` and, when it reads the tracker, `config/tracker.section.json`. This skill owns both. Change them here, copy them to every consumer, and run `python3 -B -m unittest discover -s <this skill>/evals`; it fails on any copy that differs.

The skill then reads its settings with `python3 <skill>/scripts/skills_config.py get <section> --declaration <skill>/config/<section>.section.json --root <repository>`, or imports `resolve` from the copy. Save the printed `revision` with any work that should be redone when settings or the files they point to change.
