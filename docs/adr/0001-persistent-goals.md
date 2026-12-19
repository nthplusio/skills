# Keep the goal across runs

Status: Accepted

## Context

A short request can grow into a long assignment. Choosing a separate one-shot mode at launch would make recovery depend on predicting its duration.

## Decision

Use the same persistent lead, goal and run records for all domains. Keep the goal open across runs until delivery or explicit cancellation. Count simultaneous workers for capacity. When attempts stop making progress, require evidence and a different approach before retrying. Do not impose a lifetime launch quota.

## Consequences

Even a short run needs a recoverable record. A long run can continue with new inputs without raising an arbitrary quota. Concurrency, explicit owner budgets and authorization still constrain work.
