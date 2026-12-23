# <Project>: work done and remaining

<Editor> is the only editor of this page. Workers read the mirror before starting a piece and report changes to <Editor> by message instead of editing this page.

Workers read the mirror with:

```bash
git fetch --quiet origin <project>-status && git show origin/<project>-status:STATUS.md
```

Last updated: <YYYY-MM-DD>

![Overview](<overview URL; delete this line when the host cannot show a visual>)

## Where things stand

- **Outcome so far:** <What works now, in one sentence.>
- **Delivery head:** <branch> at [`<short sha>`](<commit URL>). <CI result, with a link to the run.>
- **Mirror:** `STATUS.md` on branch `<project>-status`, committed only by <Editor>. It has no pull request and is never merged.
- **Feedback:** <Manual or verified automatic review. Where the owner responds, who reviews it, and the exact action that starts review.>

## Lanes

| Lane | Worker | Branch | State | Now |
| --- | --- | --- | --- | --- |
| 1, <purpose> | [<thread or person>](https://<link>) | <branch or —> | Working | <What it is doing, in a few words> |

## How open questions get answered

<Owner>'s rule, <YYYY-MM-DD>: answers come from these sources, in this order:

1. <First source, for example meeting recordings and transcripts>
2. <Second source, for example the design reference>
3. <Third source, for example the existing applications>
4. When necessary: <last source, for example the database, read only>

Each open question first goes to a research thread with its sources, which returns a recommendation. Only a question the sources cannot settle goes to <Owner>, as an ask in the decisions ledger with what it is holding up and the sources checked in its notes file. <Editor> decides reversible, in-scope questions itself and records them in the ledger as choices open to <Owner>'s veto.

## Remaining work

### Decisions

<Owner>'s decisions are entries in this repository's decisions ledger, `.nthplusio-skills/decisions.json`, kept with `decisions.py`. The overview shows them. This record holds none of them.

### Lane work

- [ ] **Lane <N>:** <The piece, its state and what it waits on.>

## Done

| Date | Kind | What | Where |
| --- | --- | --- | --- |
| <YYYY-MM-DD> | Delivery | <What landed, in one sentence.> Checks: <names and counts>. CI: <green or failed, with a link to the run> | [`<short sha>`](<commit URL>) |
