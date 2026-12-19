# Claude Code and Codex watchdog

Use the lead's `session_id` from the hook input as `--writer`. In Codex, check `CODEX_THREAD_ID`. In Claude Code, check `CLAUDE_CODE_SESSION_ID` or start the lead with a known UUID using `--session-id`. Never guess an ID or borrow a worker's. Keep the workspace in `<repository>/.orchestrate/<name>`.

Append the client’s entry to `hooks.Stop` in `.claude/settings.json` or `.codex/hooks.json`. Also append it to `hooks.Interrupt` and `hooks.UserPromptSubmit` with a timeout of 3 seconds. Those events pause recovery after an interrupt or a direct request such as “Pause the run.” Resume with `sync --watchdog`. Keep existing entries. Replace `<skill>` with the absolute installed skill directory. Use the `claude` command below for Claude Code:

```json
{"hooks":[{"type":"command","command":"python3 -B \"<skill>/assets/hooks/stop.py\" claude \"$CLAUDE_PROJECT_DIR\"","timeout":15}]}
```

For Codex, use this entry instead. The Git root keeps the run discoverable when the session starts in a subdirectory.

```json
{"hooks":[{"type":"command","command":"root=$(git rev-parse --show-toplevel) && python3 -B \"<skill>/assets/hooks/stop.py\" codex \"$root\"","timeout":15}]}
```

Check `/hooks` in the client and have the owner review any trust prompt. For Codex, project hooks require a trusted project and hook approval. Check `codex features list` for hook support. Claude Code skips project hooks in `--bare` mode and cannot continue a completed structured-output request.

`next.watchdog` shows the run's opt-in, not whether the client loaded the hook. At a normal stop, the hook checks only this writer's runs. When `continuation-check` says `continue`, Claude Code receives additional context and Codex receives a continuation reason. Collect existing results before retrying. Use the client's own wait mechanism for workers that cannot wake you. The hook cannot wake an already idle session or restart a crashed client.

The hook records the `progress` fingerprint and recovery count under `.orchestrate/` for this client and session. When `stop_hook_active` is true, it continues only its own recorded chain. The lowest `limits.watchdog_continuations` among actionable runs caps recoveries without progress. Accepting a task changes the fingerprint and starts a fresh count; notes and routine inspections do not. A new turn starts a new chain. The client can stop sooner. With an older recorder that omits `progress`, the hook requests at most one continuation per turn.
