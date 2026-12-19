# Claude Code decisions document

Check the live `Artifact` tool against discovery's `claude-ai-artifact` destination. When available, run `publication --document`. Publish `path` as `file_path` with the title “Decisions”. For updates, pass the existing `url`. Reconcile conflicts instead of forcing an overwrite. After success, run `publish URL --revision HASH` with the revision from before upload. If this session lacks the tool, use `publication --file` only when the ledger permits local delivery.
