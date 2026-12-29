# Claude Code and Codex watchdog

Use the lead's `session_id` from the hook input as `--writer`. In Codex, check `CODEX_THREAD_ID`. In Claude Code, check `CLAUDE_CODE_SESSION_ID` or start the lead with a known UUID using `--session-id`. Never guess an ID or borrow a worker's. Keep the workspace in `<repository>/.orchestrate/<name>`.

**In Claude Code, first check how this skill was installed.** When its name is `orchestrating-work:orchestrating-work`, it is a plugin and already runs these hooks from its own `hooks/hooks.json`, which follows every update. Add nothing to settings. With the owner's agreement, remove any settings entry that runs this skill's `stop.py` or `orchestrate-resume.py` from `plugins/cache/`: an update changes that folder, Claude Code deletes the old one after 14 days, and the entry then blocks every prompt. The plugin warns at session start while one remains. Follow the rest of this section for any other install.

Append the client’s entry to `hooks.Stop` in `.claude/settings.json` or `.codex/hooks.json`. Also append it to `hooks.Interrupt` and `hooks.UserPromptSubmit` with a timeout of 3 seconds. An interrupt or a prompt starting with “Stop” can set `watchdog.paused`. The marker suspends automatic recovery only. Read the whole instruction, including corrections, and use `sync --watchdog` only after confirming continued monitoring. Keep existing entries. Replace `<skill>` with the absolute installed skill directory. Use the `claude` command below for Claude Code. Keep its `|| true`: when the file is missing, Python's exit code would otherwise block every prompt.

```json
{"hooks":[{"type":"command","command":"python3 -B \"<skill>/assets/hooks/stop.py\" claude \"$CLAUDE_PROJECT_DIR\" || true","timeout":15}]}
```

For Codex, use this entry instead. The Git root keeps the run discoverable when the session starts in a subdirectory.

```json
{"hooks":[{"type":"command","command":"root=$(git rev-parse --show-toplevel) && python3 -B \"<skill>/assets/hooks/stop.py\" codex \"$root\"","timeout":15}]}
```

Check `/hooks` in the client and have the owner review any trust prompt. For Codex, project hooks require a trusted project and hook approval. Check `codex features list` for hook support. Claude Code skips project hooks in `--bare` mode and cannot continue a completed structured-output request.

`next.watchdog` shows the run's opt-in, not whether the client loaded the hook. At a normal stop, the hook checks only this writer's runs. When an eligible action can wake the lead, Claude Code receives additional context and Codex receives a continuation reason. Collect existing results before retrying. Use `--collect report` even for transfers. Confirm a [standing monitor](coordination.md#standing-monitor) or an authorized alternative before yielding. The hook cannot wake an already idle session or restart a crashed client.

The hook records the `progress` fingerprint and recovery count under `.orchestrate/` for this client and session. When `stop_hook_active` is true, it continues only its own recorded chain. The lowest `limits.watchdog_wakes` among actionable runs caps recoveries without progress. Accepting a task changes the fingerprint and starts a fresh count; notes and routine inspections do not. A new turn starts a new chain. The client can stop sooner. With an older recorder that omits `progress`, the hook requests at most one recovery per turn.

## Recover from a hook or recorder fault

Keep the protocol 2 adapters and `assets/hooks/diagnostics.py` with the same installed recorder. Stop allows the recorder 9 seconds, leaving time to record a timeout before the 10-second check. A failed check leaves work unknown. Read the local fault on entry, run `resume`, and have the maintainer repeat the failed check for that scope. Continue independent work. If the hook cannot save a diagnostic, hand off the fault immediately for manual recovery without an automatic retry.

After an unexplained refusal, use the action's `id` and `inputDigest` from `next` on its own run. Run `run.py diagnostic <workspace> --writer <handle> --seen <token> --action <id> --input-digest <digest> --failed <command> --reason refused` to reload once. Use only the command name. If a prerequisite changed, follow the new action. Otherwise the recorder suppresses this retry across restarts. After a successful manual repair check, replace `--failed <command> --reason refused` with `--repaired <check-reference>` and use a fresh token. Reconcile uncertain external effects against their receipts and destinations before any retry. Checkpoints exclude `.orchestrate/.diagnostics/`.
