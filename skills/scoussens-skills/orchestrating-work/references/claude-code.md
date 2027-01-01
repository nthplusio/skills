# Claude Code

Read this only when the lead runs in Claude Code. When a tool's own description or schema differs, the tool is right. For automatic recovery, use the [Stop hook](stop.md) in addition to the compaction hook.

- **Kinds on a cheaper seat.** An owner: `background session` (`claude --bg` in a shell, research preview) or `non-interactive session` (`claude -p`). Both take `--model` and `--effort`, so split `provider/name@effort` into those two. The entry does not say which model values `--model` accepts and no command lists them; try one before the first dispatch. A helper: `subagent` (`Agent`) takes `model` as an alias only (sonnet, opus, haiku, fable); a full model ID needs a definition. `effort` on the call needs v2.1.292 or later. A `teammate` has a model fixed at spawn and no established effort.
- **Model list.** No command prints one. Open the models page of the current documentation now and write the `--models` file from it, or from what the owner reads out of the `/model` picker. Use full names such as `claude-opus-5-5`, because an alias hides which version ran. Tell the owner where the list came from. For an `Agent` call, pass the alias of the seat's family.
- **Check the model that ran.** An alias in your own family runs your version, `CLAUDE_CODE_SUBAGENT_MODEL_FORCE=1` overrides the call, and an `availableModels` allowlist can substitute another model. Record the model each agent really used.
- **Kinds on your own model.** `fork` (`Agent` with `subagent_type: fork`) always runs on your model, and so does a `forked skill`, whose model comes from its own frontmatter instead of the call; check that before you rely on it. Use them for short work you consume in the same turn, and record them with `--model <your model>`. The recorder refuses a file-changing task on either unless the task sets `"agent": "helper"`.
- **Unpublished work.** A `background session` moves into its own worktree that branches from the remote's default branch, not your HEAD, so it never sees uncommitted files. Push the starting commit, or set `worktree.baseRef` to `head` for committed work and record the launch with `--route transfer`, since the recorder otherwise refuses an isolated kind without push authority. It edits your checkout in place when you launch it from a linked worktree, outside a Git repository, or with `worktree.bgIsolation` set to `none`. A `cloud session` clones the current directory's GitHub remote at the current branch, so push first; a repository on another host cannot push back. A subagent's `isolation: worktree` branches from the remote's default branch too.
- **Kinds that share your checkout.** A `teammate` has no worktree, and `subagent`, `fork` and `non-interactive session` work in your directory unless asked otherwise. Give parallel writers separate worktrees (`isolation: worktree` on the call, `--worktree <name>` on `claude -p`) or separate files. A shell command can still write into your checkout.
- **Learn that it finished: each.** A `teammate` reports through an idle notification that carries its final answer.
- **Learn that it finished: together.** `claude -p` holds your shell until the run ends and prints `result` and `session_id` with `--output-format json`. A `workflow agent` (`Workflow`) returns one consolidated result for the whole run.
- **Learn that it finished: pull.** A `background session` and a `cloud session` never report to you. Poll `claude agents --json --all`, read `claude logs <id>`, or put your own session name in the brief and ask the worker to `SendMessage` its result; read your name from the first line of the `ListAgents` listing (v2.1.239 or later). Passing `notify_when_idle` to `SendMessage` works only from the main conversation, for a local session, on v2.1.236 or later, and lapses after 12 hours. For a cloud session, no command reads its state; look for its pushed branch or pull request.
- **Learn that it finished: not established.** A `subagent`, `fork` and `forked skill` return their final report as the tool result when you wait, or in a later turn when they run in the background, which is the default in an interactive session.
- **Follow up.** `SendMessage` to a `background session`, a running `non-interactive session`, a `teammate` (by name) or a `subagent` (by agent ID, which resumes it with its history). Later: `claude --resume <full session ID> --bg`, `claude -p --resume <session-id>`, or `claude -p --cloud <session-id>` for a cloud session, which queues without a reply. For `fork` and `forked skill` it is not established; a `workflow agent` cannot be followed up, and a stopped run restarts with `resumeFromRunId`.
- **Handle.** Pass `--handle-kind` with the kind's `native` name: `background session`, `non-interactive session`, `cloud session`, `teammate`, `subagent`, `fork`, `workflow agent`, or `forked skill`. The handle is the short ID that `claude --bg` prints, the `session_id` of a `claude -p` run, the teammate's name, or the subagent's agent ID. How you learn a cloud session's ID is not established; its menu at claude.ai/code is the documented source.
- **Launch only through a shell.** Owners start from a shell, not a tool. Whether a `--bg` or `-p` session started from your Bash tool is trusted, saved and listed like one a person starts was not verified; test one before a real dispatch. A session started that way carries `CLAUDE_CODE_CHILD_SESSION=1`, and auto memory cannot be on in it.
- **Gates.** Background sessions and agent view are a research preview that `disableAgentView` turns off. Teammates need `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`, work only in an interactive session, and allow one team. A cloud session needs a claude.ai sign-in and does not work on Bedrock, Google Cloud's Agent Platform or Microsoft Foundry. On the Pro plan, workflows are off until turned on in `/config`.
- **Stalls.** A background session at a permission prompt shows `blocked`, and a reply does not answer it; a person must attach. `claude -p` starts in Manual mode and denies any call that needs approval unless `--allowedTools`, `--permission-mode` or an allow rule covers it.
- **Close.** `next` prints Claude Code's way to close each kind and what to fetch first under `closing`. Close only an agent `toClose` lists. A `non-interactive session` ended when its command returned, so record it with `close` once it is listed.
- **Writer.** Pass your own `session_id` as `--writer`; the resume hook matches your run by it. Read it from `$CLAUDE_CODE_SESSION_ID`; with any other writer the hook prints nothing and the recorder cannot verify the owner's messages.
- **Resume hook.** A plugin install already runs it, together with the Stop, UserPromptSubmit and Interrupt hooks. Do what [stop.md](stop.md) says for a plugin and tell the owner the hooks are active; they do nothing until this session leads a run, and the Stop hook also needs `init --watchdog`. For any other install, merge this into `.claude/settings.json`, keeping the hooks already there, with the path to this skill:

  ```json
  {"hooks": {"SessionStart": [{"matcher": "compact", "hooks": [{"type": "command",
    "command": "python3 -B <this skill>/assets/hooks/claude-code/orchestrate-resume.py"}]}]}}
  ```

  After a compaction it runs `run.py leads --hook "Claude Code"` and adds the pointer to `resume` it prints, so running that command records the Claude Code hook as `exercised` on the resume card. When `run.py` cannot run, the hook prints a recovery fault instead of staying silent. Set `ORCHESTRATE_RUN_PY` when the hook file is copied out of the skill. For automatic recovery at a turn end outside a plugin install, also add the Stop, UserPromptSubmit and Interrupt entries from [stop.md](stop.md); they live in the same `hooks` object as this one.
- **After a compaction.** Run `resume --root <root> --handle <your session_id>`, restore this skill's text as `compaction.restore` says if you no longer hold it, then follow `next`.
- **Worker lifecycle.** Subagents end by themselves and are helpers, so nothing needs archiving. Background sessions you started are listed with `claude --resume` or by their `session_id` files. Record their state as `working`, `idle` or ended. A session ended when it no longer appears is still `missing`, not closed, until you confirm it terminated.
- **Owner controls.** Follow [Verify what the owner typed](#verify-what-the-owner-typed) to record an approval, denial, pause, release or cancellation, and [Link a card answer](#link-a-card-answer) to record a decision.
- **Not established.** Input names for `Agent`, `Workflow` and `SendMessage` come from the Agent SDK reference, and `SendMessage` has no input reference beyond `to`, `summary` and `notify_when_idle`. Read each tool's own schema in the session before the first dispatch.

## Verify what the owner typed

Leave `ORCHESTRATE_OBSERVATIONS` unset. The recorder reads the lead's own session file and accepts only a message that a person typed there, including one typed while you were busy. Run `python3 -B <skill>/scripts/intake.py claude-sources <workspace>` to list the IDs, times and kinds without the text. Pass `id` as `--source-ref` and `author`, always `local-user`, as `--principal`.

The whole message must be one of these forms. Anything else is listed as `request` and approves nothing. For a permission, first try a [card the owner answers by letter](lifecycle.md#verify-the-original-message-or-rule). For any other control, fill in the IDs, show the owner the exact line and ask them to type it alone:

```text
Allow <action> on <target> for goal <goal-id> [run <workspace-name>] [to <recipient>] [until <ISO-time-with-offset>]
Deny <action> on <target> for goal <goal-id> [run <workspace-name>] [to <recipient>] [until <ISO-time-with-offset>]
Revoke <grant-id> for goal <goal-id> [run <workspace-name>]
Pause goal <goal-id> [run <workspace-name>] until <release condition>
Resume goal <goal-id> [run <workspace-name>]
Cancel goal <goal-id>
```

Read the goal ID from `parent.json`. Take the action from [lifecycle](lifecycle.md). Use one word per placeholder except the release condition. Include `to` only for a transfer, where it is required. Add `--writer "$CLAUDE_CODE_SESSION_ID" --seen <fresh-token>` to each write:

- **Approval or denial:** `run.py grant <workspace> --source-channel owner-direct --authenticated --action <action> --target <target>` with the source flags and any matching `--deny`, `--recipient` and `--until`. To revoke, replace the action and target with `--revoke <grant-id>`.
- **Pause:** `run.py record <workspace> --kind pause --scope <goal or workspace name> --text '<exact message>'` with the source flags. Hold launches as soon as the owner asks in any words, then get the exact line.
- **Release:** the same with `--kind resume --pause-ref <pause message ID>`. A `Resume` message releases the latest pause recorded for its scope before it was sent, so record the pause first.
- **Cancellation:** `--kind cancel --scope goal`. Stop affected work immediately, even before you verify the message.

**What does not count as a control:** `claude -p` and Agent SDK prompts, slash commands and their arguments, reports from agents, messages from other sessions, scheduled prompts, shell output, compaction summaries, and messages with an image. A lead started with `claude -p` therefore cannot record an approval; ask the owner to open the session with `claude --resume <session-id>`.

An approval holds only while its message stays in the session. If the owner rewinds past it, the approval lapses. If they rewind past a release, the pause returns. If a message the owner just typed is missing, run `claude-sources` once more, because Claude Code writes the file with a short delay. If it stays missing, treat it as unverified.

**Limits to disclose before relying on an approval.** The session file is an ordinary local file in an undocumented format, read on 2.1.358. It shows that a person typed the message, not who. Any process running as the same user could alter it, including your own shell and your workers. Never write to it or type into the owner's terminal.

## Track what the owner asks

`resume`, `next` and `stop-check` read the same session file and list every request the owner typed since you became the lead, including one typed while you were busy. `next` picks up new messages without another `resume`. [Route each part](intake.md#route-the-leads-own-conversation) of `next.intake` before you end the turn. Controls and card answers need a disposition too, after you record them.

- **Where the list starts:** the latest message at the first `resume`. `next.intakeRanges.lead.untracked` counts earlier requests it skipped.
- **Author unverified:** a prompt from `claude -p` or the Agent SDK. Track the work, but take no authority from it.
- **Whole messages:** a slash command is one part. For a message with an image, only the text is recorded, so look at the image before you route it. A message without text shows as `[Message without text]`.
- **Left out:** agent reports, messages from other sessions, scheduled prompts, shell commands and compaction summaries.

**When the owner rewinds past a request, it leaves the list.** Stop any worker on it, retire its task and [retire that task's checks](quality.md), which block every launch until you do. If you had recorded a directive from it, `next.directiveGaps` names the `resolve-directive --request <id> --rewound` command to run in every member. The recorder refuses that command unless the message was really rewound.

A `gap` means a recorded message is missing from the session file altogether, or the file cannot be read. Tell the owner, restore the file and run `intake-sync --role lead`.

## Verify the goal approval

`init` reads the lead's session file and starts a new goal only on a message that a person typed there, that holds nothing but the `Approve goal <code>` line and that came after `goal.py page` last ran. Show the line and ask them to type it alone. If the message they just typed is missing, run `init` once more, because Claude Code writes the file with a short delay.

## Link a card answer

Follow [one presenter per revision](decisions.md#one-presenter-per-revision) with these steps:

1. Run `claim-card`, then send the exact `card` output as ordinary message text, outside code blocks and quotes. With no reply buttons, end with the line to type, such as `Reply D7a, D8b`, after a blank line. Never use `AskUserQuestion`: the recorder cannot verify its answers.
2. Run `claude-sources`. Pass the `id` of the `card` row whose `part` is the decision as `--receipt` to `reconcile-card`, a choice line too, or `absent` for one you never sent. Reconcile a card that ended your turn once the owner answers.
3. Find the `ruling` or `veto` rows for the owner's message. For each, run `run.py reply-card <workspace> --part D7 --source-ref <id> --principal local-user --text '<exact message>'`. For an ask the ledger already holds as answered, use `link-ruling --decision D7 --part D7 --purpose design` with the same source.

An answer must name every number and letter, such as `D7a`, `7 a. 8 b.` or `7a and 8b`, and nothing else. When no `ruling` row appears for an answer, record nothing and ask for a numbered reply. An answer typed before its card appeared does not count, even if it reached you afterwards.

- **Earlier answer without a letter:** if the owner answered a design card in words such as "Go with UTC" and no claim exists for it, run `python3 -B <skill>/scripts/intake.py confirm <workspace> D7`. Check the earlier wording and show the exact output alone. The owner types `Confirm D7a`. Then use `link-ruling` with that message. For missing evidence, show a new card.
- **Launch limit:** use the question and options in [Amp's launch card](amp.md#link-a-card-reply). The owner types the number, letter and whole option, such as `D7a. Limit goal <goal-id> to 5 worker starts.` Then run `budget`.
- **Requirement change:** use a [requirement card](amp.md#change-a-requirement). The owner types `D7a`. Then run `quality.py amend`.
- **Card with steps:** the owner types `D7 done` and nothing else.
- **One exact command:** show an `action` card with a single step quoting the line, with no other text in the message. Record the control first, then `reply-card` with the same source.

Rewinding past the card or its answer withdraws the ruling, and dependent work stops until the owner answers again.
