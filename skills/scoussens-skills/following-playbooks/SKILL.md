---
name: following-playbooks
description: >-
  The first step when asked to fix a bug (even with a suspected cause given), explain why
  something happens (even if nothing should change), refactor or remove duplication, make
  something faster, add a feature, prototype, match a design exactly or compare versions.
  That includes reports such as "it's broken", "rows go missing", "any idea why" and "what
  happened". Load it before reading the code, however small the task looks, because its
  checks catch wrong first guesses, missed sibling bugs and unproven results. Each
  playbook is one short page. Also use when independently verifying finished work, writing
  or opening a pull request, fixing a PR's conflicts, comments or failing checks,
  continuing where another session left off, when a brief names a playbook, or to add or
  improve one. Not for coordinating several agents (use orchestrating-work), reviewing
  pull requests, questions about what code does, or edits whose correctness is plain from
  the diff, such as a typo.
---

# Following playbooks

A playbook says how to do one kind of work and what proves it is done. Each is one file in `playbooks/`.

## Pick one

If a brief names a playbook, use that one. Otherwise match the result you were asked for:

| Playbook | Use it when the result is |
| --- | --- |
| [bug-fix](playbooks/bug-fix.md) | Wrong behavior corrected |
| [refactor](playbooks/refactor.md) | A better structure with the same behavior |
| [performance](playbooks/performance.md) | A measured number improved |
| [investigation](playbooks/investigation.md) | An explanation or diagnosis, with nothing changed |
| [prototype](playbooks/prototype.md) | A decision, reached by building something disposable |
| [feature](playbooks/feature.md) | New behavior someone can use |
| [visual-match](playbooks/visual-match.md) | A screen or component that looks identical to a baseline |
| [evaluation](playbooks/evaluation.md) | Knowing which version is better when results vary |
| [verification](playbooks/verification.md) | An independent verdict on finished work |
| [open-pr](playbooks/open-pr.md) | Finished work in a pull request that is quick to review |
| [pr-to-green](playbooks/pr-to-green.md) | One open pull request made ready to merge |
| [pick-up-work](playbooks/pick-up-work.md) | Someone's unfinished work continued to its goal |

If none fits, work without one. For an edit whose correctness is obvious from the diff, skip the playbook.

## Follow it

1. Read the whole playbook, then turn its steps into your checklist. When a step cannot apply, keep it on the list with the reason.
2. The request or brief decides scope, permissions, acceptance checks and report format. Where it differs from the playbook, follow it. A playbook grants no permission to push, publish, delete or contact anyone.
3. Finish each step's evidence before starting the next step. Evidence is something you ran or captured. If the environment stops you, report that step as unproven.
4. When the work turns into another kind, finish or set aside the current piece and open that playbook. A bug found during a refactor is a separate change. If the brief does not cover the new work, report it as a follow-up.
5. Report what the playbook's **Report** section asks for, in the format your brief requires.
6. If a step misled you, or a missing step cost you a failed attempt, add one line to your report: `Playbook feedback: <playbook>, <step>, <what happened>`. Leave the playbook file alone unless changing it is your task.

## Add or change a playbook

Read [maintaining playbooks](references/maintaining.md) when asked to add a playbook, act on playbook feedback, or turn a lesson into a rule.

Several methods here are adapted from the pstack playbooks in Cursor's plugins repository (MIT licence, Copyright (c) 2026 Lauren Tan).
