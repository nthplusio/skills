# Codex

Read this only when the lead runs in Codex. When a tool's own description or schema differs, the tool is right. This skill ships no compaction hook for Codex, so after a compaction or in a new session run `resume` yourself; the resume card then lists no `exercised` hook for Codex.

- **Writer.** Pass the lead session's ID as `--writer`: the `session_id` in the hook input, or `CODEX_THREAD_ID` in the environment. Never borrow a worker's ID or guess one.
- **Turn-end recovery.** Install the Codex entries from the [Stop hook adapter](stop.md) in `.codex/hooks.json`. Project hooks need a trusted project and hook approval; check `codex features list` for hook support and review the hook in the client before you rely on it. Match the writer to the lead session, never a helper. A Stop hook cannot wake a session after it returns to idle.
- **Model list.** Write the `--models` file from the models and reasoning levels the current session offers. If you cannot list them, ask the owner to read them from the model picker.
- **Collection.** Check the current session's tools against `delegates.collect`. Request `--collect report` even for transfers. Confirm a [standing monitor](coordination.md#standing-monitor) or an owner-authorized scheduled check before yielding. Use `--wake wait` only for short local commands.
- **Worker lifecycle.** The saved harness facts for Codex say how its agents are listed and closed. List every worker the host shows, record each one's model and state, and treat a worker the host cannot list as unverified.
