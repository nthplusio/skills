# Require a configured backup for each role

Status: Accepted

## Context

A provider limit can interrupt several workers at once. The host can accept a model change while still refusing the next message. Treating that change as a restart loses work. Starting replacements immediately can duplicate it.

## Decision

After the host confirms a usage limit, the lead records which profile ran out and uses only the backup roles configured for that run. An unmapped role waits. The lead keeps healthy workers on their assignments and checks the effective model, effort and activity or new result before counting a reused worker as restarted.

## Consequences

The lead can keep independent work moving without choosing a provider on the owner's behalf. A profile change grants no extra capacity or spending authority and resets no attempt history. When both profiles run out, new launches wait for confirmed recovery. A predicted reset time alone cannot clear a limit.
