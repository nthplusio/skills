# Take the kickoff answers as a run's authority and stop the merge check at mistakes

Status: Accepted

## Context

After the owner approved a goal and answered its setup questions, the recorder still asked for an exact typed permission line before each push and pull request. On 31 December 2026 the owner said the lead should decide when a stacked pull request is ready and merge it into the integration branch itself.

Independent checks of the first version pushed and merged unchecked work past the new rules. Eight rounds each closed the ways found and found more. Every way that remained needed the lead to edit its own plan or move a branch by hand.

## Decision

The owner's kickoff answers carry a run's authority to push, open pull requests and merge its own stack (D83a). The lead merges a stacked pull request into the integration branch once an independent check and CI have passed on it, sets the records folder itself, and can be given a permission by letter on a card.

The recorder refuses what those answers do not cover. A push carries only the run's integrated work to one of its own branches, and a stack merge brings only commits a passed check named (D92). Widening a run's authority after kickoff needs a recorded owner answer, a cancelled goal authorizes nothing, and CI evidence must identify the commit merged (D93).

The merge check stops at mistakes (D117a). A lead's own plan edits and local branch moves are taken as its word.

## Consequences

An owner approves a goal once and receives one pull request. Anything wider than the kickoff answers still needs the owner's recorded answer or grant.

The recorder does not bind a lead acting against its own record: the lead holds the Git credentials and writes the plan. The ways round that the checks found and the owner accepted are listed in the notes of D121. A future change that tightens the check reopens that trade and needs the owner's ruling.
