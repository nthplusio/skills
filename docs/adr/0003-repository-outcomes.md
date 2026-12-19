# Keep the outcome at the plan's address

Status: Accepted

## Context

Conversation history and private run state cannot tell a new checkout what the team intended. A permanent task log obscures the decisions future work must respect.

## Decision

Commit the working plan, scoped rulings and supporting notes in the repository. After verifying the result and reconciling worker closure, replace the plan in place with the outcome and link lasting choices to architecture decisions. Keep permissions and raw recovery records private.

## Consequences

Readers can follow one stable link and recover the original plan from Git. The outcome records what happened. It cannot grant authority or replace a private checkpoint.
