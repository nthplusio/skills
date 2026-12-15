# Multi-agent runs

This extension says which skill owns a multi-agent run that starts from a pstack skill. A run means work with a written plan, several workers or verifiers in their own contexts, and progress that must survive a compaction or a new session.

## A run belongs to `orchestrating-work`

Load the `orchestrating-work` skill when the user asks to orchestrate a goal, fan work out across agents or threads, or run a multi-agent build. It first decides whether the work should fan out at all. Then it owns the run: the plan, task state and handoffs in `.orchestrate/<slug>/`, which only its recorder `scripts/run.py` writes; each task's model and effort; which paths each worker may change; integration; the one final check; and closing finished workers.

Task status lives only in that run's `state.json`. Tickets and a project record link to the run's files or are written from them. Do not track the run's tasks in a second place, such as a `children.tsv`.

When `orchestrating-work` is not installed, tell the user that it ships in the pack `pstack-sync` came from and is missing here. Do not build a scheduler or a task store in its place.

## Bounded fan-out stays with the pstack skill

`swarm`, `arena`, `interrogate` and a playbook step that spawns subagents each fan out, collect and return one result inside the current task. They need no run record; follow them as written. The lead or a worker of a run can use them inside its own task.
