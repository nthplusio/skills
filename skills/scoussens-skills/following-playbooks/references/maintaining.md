# Maintaining playbooks

The files in `playbooks/` are the only copy of each method. The orchestrator passes on a playbook's name and keeps no list of its own, so adding one needs no change there.

## Add one

1. Check that no current playbook covers the work. A new one earns its place when its order of steps or its proof differs. If only the subject differs, add a rule to the existing playbook.
2. Create `playbooks/<name>.md`, named in lower-case words joined by hyphens, in this shape:

   ```markdown
   # <Title>

   Use when <the result wanted>. <What to use instead for the nearest neighbor.>

   ## Steps

   1. **<Action>.** <What to do, and the evidence that finishes the step.>

   ## Done when

   <Conditions someone else could check.>

   ## Report

   <What the reader needs, in order.>
   ```

3. Add its row to the table in `SKILL.md`. If its trigger words are new, add them to the skill's description too.
4. Add a case to `evals/evals.json`: a realistic request whose plausible shortcut the playbook should prevent.
5. Run `python3 -B -m unittest discover -s <this skill>/evals`. It fails when a file, its row, its shape or its case is missing.

## Change one

Start from something that happened: a `Playbook feedback` line, a failed check, or an owner's correction.

1. Name the mistake and the step that allowed it. If the step was clear and was skipped, make its evidence easier to check before adding another rule.
2. Change that step. Add a `## Traps` section only for a mistake that belongs to no single step, one line each, stating the mistake and what to do instead.
3. Look for a rule the new one replaces, and delete it. Keep each playbook under 450 words so a worker reads all of it.
4. Add or extend the eval case that would have caught the mistake. In the pack's repository, give it a [trial](../evals/trials.py) when files or the reply can show the result, then run `scripts/trial.py` to compare your version with the last one.
5. Explain the incident in the commit message. The playbook holds the rule, without its history. Leave out names of clients, people and private projects.

One incident justifies fixing an unclear step. Before adding a new step that every future task will pay for, look for a second incident or run the eval case with and without it.
