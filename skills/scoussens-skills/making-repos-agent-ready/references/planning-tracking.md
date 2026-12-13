# Planning and tracking

The repository decides how its work is tracked. Read that decision from the pack's shared configuration; do not bring in a ticketing workflow the repository does not control.

## Read the tracker settings

```bash
python3 <this skill>/scripts/skills_config.py get tracker --declaration <this skill>/config/tracker.section.json --root <repository>
```

Its `repository.remote` is `null` unless a personal entry matches by remote; read the remote from the survey's `git.remote` instead. Read every file `tracker.policy` points to. Note which keys have values, and name any `personal_overrides` and `ignored` keys in the assessment, because a teammate will not see personal values.

Mark `planning.tracker-config`:

- `pass` when `tracker.kind` is set and the policy files say where tickets live and who changes their status, or the repository's instructions say so unambiguously.
- `gap` when neither the settings nor the instructions say. The fix is a `configuring-skills` setup: propose each value from repository evidence (an existing `docs/agents/issue-tracker.md`, issue templates, a tracker named in the README or in commit trailers), and mark the fix `shared: true`, because teammates share `.nthplusio-skills/config.json`. Write it through `configuring-skills` after the plan gate. When that skill is not installed, list the exact values to set in the plan and leave the file alone.

## Ticket template

Check the file `tracker.template` names, or the repository's issue templates. A template passes when it asks for the problem, acceptance criteria, and how to verify. When it lacks one of those, the fix adds the missing field to the existing template; when there is none, the fix adds one and, with the tracker fix, points `tracker.template` at it.

## Filing the readiness plan

The plan lives in `.nthplusio-skills/agent-readiness.json`. File it as tickets only when work spans sessions (such as deferred hosted fixes) or the owner asks. Then load `working-tickets` and follow the repository's tracker policy; each tracker write waits for the owner's approval and respects `tracker.writes`. In Assisted and Auto mode, file them at the final gate, before the push, and record each ticket's link in the plan entry's `ticket` field on the same branch. A ticket filed after the push goes in the pull request body, and the next rerun copies it into the record in Step 2. In Plan mode, record the link in the scratch record, or in the kept record's branch when the owner keeps it.

## Decisions

Decisions an agent needs but cannot infer from code belong in files the instruction file points to, such as `docs/decisions/` or the repository's existing plans folder. Record what was decided, what was rejected, and why. Do not create a decision log when the repository has nothing to record yet.
