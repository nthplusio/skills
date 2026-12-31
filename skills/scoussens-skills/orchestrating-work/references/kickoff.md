# Setup questions

Ask the owner how to run a new goal in one message, after they approve the goal through `defining-goals` and before you plan it. Their saved settings are the recommended answers, so accepting them takes one reply.

**Ask** at the start of a new goal the owner gives you directly, whatever its size. When it looks too small for a run, or this session cannot launch agents, say so above the questions and offer to do the approved goal without a run. The owner chooses. In a session that takes no reply, still end with the questions, because the owner can answer in the next one. **Skip the message** when you resume, continue a goal, lead at depth 2, or the owner says to use the defaults. In that last case run step 1, then `apply --defaults`.

1. Save the harness's model list as [naming a model](plan.md#naming-a-model) describes. Pass it as `--models <file>` to both commands below, so the owner sees the versions the run will use. When you run on another model or effort than the `lead` seat, also pass yours as `--lead <model>@<effort>` to both, and record it in [`plan.leadModel`](plan.md#choosing-a-seat).
2. Read the request for answers it already holds. "Push branches as you go" settles S4b. Pass those as `--given "S4b"`. Count only what the owner said, not what you infer they would like.
3. Run `python3 -B <this skill>/scripts/kickoff.py questions --root <repository> --models <file> [--given "..."]`. When `warnings` says the harness offers no model of a family, the list is probably incomplete: complete it from its source and run the command again. Tell the owner about any warning that remains. Send its `message` unchanged as an ordinary reply, not a dialog. Where the harness has reply buttons, offer `acceptAll` as one. If `message` is null, everything is settled.
4. While you wait, you may read code and size the work. Do not run `init` or launch anyone.
5. Run `kickoff.py apply --root <repository> --models <file> [--given "..."] --reply "<their whole reply>"`. It refuses words it cannot read, such as a condition. Ask about that part, then pass the answers it settles.
6. Copy the goal, `acceptanceCriteria` and `decisionAreas` that `goal.py approve` printed into `plan.json` unchanged. Merge the printed `plan` fields into it and add the systems the owner named to `authority.offLimits`. Tell the owner in one line which answers apply, including any listed under `recommended`.

| Question | Sets |
| --- | --- |
| S1, decisions | `determination` for this run |
| S2, models | `setup.models`: `economy` uses the general model for judgment work, `strong` uses the judgment model for general work. `strong` is left out when that model outranks the lead, because the plan check would refuse the run |
| S3, workers | `setup.concurrent`. `S3=4` picks a number that is not listed |
| S4, publishing | `authority.pushBranches`, `authority.openPullRequest` and `authority.mergeStack`. Left out when the root is not in Git |
| S5, checker | `setup.checker`: `different` moves the `verifier` seat to a model that does none of the work, `saved` keeps the saved one. Left out when the saved checker already differs, or no other configured model is as strong |

These answers change this run only. When the owner wants to keep them, save them with `configuring-skills`.

S4 holds for the whole run, so ask for no typed permission it already gives. S4d lets you [merge the run's own stacked branches](integration.md#merge-a-stacked-branch). Merging into the default or base branch, deployment and spending still need a [verified grant](lifecycle.md#verify-the-original-message-or-rule).

The questions use `S` numbers so a reply can never answer a decision card, which uses `D`. Keep them out of the decision ledger. After `init`, the reply can appear in `next.intake`. Route it as `clarification`, and cite the message that stated the goal, not this reply or the approval, when you record the directive.

To change an answer mid-run, edit `plan.setup` and run `sync --refresh-settings`. For a wider S4, put its options word for word on an `approval` card, record the owner's letter with `reply-card`, edit `authority` and `sync`. The newest answer holds.
