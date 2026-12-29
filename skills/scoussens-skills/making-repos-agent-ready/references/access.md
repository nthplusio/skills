# Access

Agents need more than a repository that builds. They read logs, query staging, call hosted tools and open shells. An installed CLI and a stored token make that look ready, and the gap shows only when someone runs the real command. Each session then rediscovers it.

An **operation** here is one thing the repository expects an agent to do through a tool or service outside its own code, such as "read staging logs" or "list open pull requests". This file covers what the repository needs. `harness-discovery` covers what the agent product can do, and [hosted access](hosted-access.md) covers reading settings for this assessment.

## List the operations

Search where the repository names them: instruction files, `docs/`, project skills, setup and resume scripts, CI, checked-in tool or MCP server config, and closed tickets or plans. Tickets matter, because a person may have done the work by hand and never documented it. Then list what the session holds: installed service CLIs, connected tool servers, and the names of credential variables. Print variable names only, never values.

Match the two lists. An operation with no credential is a lead, and so is a credential or connection no document mentions. Merge commands that need the same tool, credential and environment into one operation, and leave out services no agent task touches.

## Try the real operation

A version number, a login check or a status call proves only itself. Run the operation, using its smallest read. When such a check passes but the operation fails, record both results and tell the owner in your answer that the check is misleading, because people and agents will keep trusting it.

**Without asking**, make read-only calls outside production with access the session already has.

**Ask first, once, during the survey**, in the same message as the hosted-access asks, before any call that:

- reaches production, or could reach it because the command names no environment or you cannot tell which one it uses
- opens a shell or runs a command on a running service
- touches a customer's system or data
- writes anything, including creating a key, signing in or changing a CLI's saved config

List each operation in that message with the exact command, what it reaches, and what stays `unknown` without it. The repository's own stricter rules always win. Approval covers the listed commands only. An operation the owner declines, or has not answered yet, stays `unknown`.

A documented command can fall on the ask-first list. Read what it defaults to before you run it, and name a non-production environment when the tool accepts one. Read setup, resume and helper scripts for the same reason before running them.

When an operation fails, record the exact error, then isolate the cause with one change at a time. Expect more than one cause: fixing the first often reveals the next. Common ones are a missing credential, two credentials where the wrong one wins, an untrusted host, a login that exists only on one person's machine, a missing tool, and a command written for a different environment. Set or unset a variable for one command only (`env -u NAME <command>`). When isolating a cause would need an ask-first call, stop there and say what is still untested.

## Mark the items

List every operation you found in the evidence, including the ones you did not run, with its environment and result. When you update the evidence after a fix, keep any misleading check and its result until the operation itself works, because the next assessment starts from this record. Give each operation its own status for each item, then give the item its worst one: any `gap` makes it a `gap`, otherwise any `unknown` makes it `unknown`. Only `access.works-fresh` depends on running the operation. Judge `access.limits` and `access.documented` from the docs, scripts and command help, so a missing runbook or a production default is a `gap` even when the operation was never run. Mark all three items `n/a` only when the search found no operation, and say where you looked.

For `access.works-fresh`, an operation:

- passes when it worked in a new session with no manual step, in each environment the repository's agents use
- is a `gap` when it failed, or worked only after a manual step in this session
- is `unknown` when it was not run, or ran only in a session that had been changed by hand

## Choose the fix

Take the first of these that does the job:

1. **Avoid the access.** Logs, a status endpoint or a local copy may answer the question.
2. **Use a narrow credential.** Prefer short-lived identity from the runtime over a stored secret, and read-only over read-write, limited to one project and to non-production.
3. **Store a dedicated credential** in the harness's or host's secret store. Give it its own name, so it can be revoked without breaking a person's access. Never reuse a personal key.

When the operation then works as documented, stop there and fix the docs. Add a committed helper script only when there is a trap to hide, such as conflicting credentials or a key that must reach a file. A helper:

- requires the environment as an argument, so production is never the default
- names the missing credential and where to set it when one is absent
- resolves conflicting credentials for its own process, without changing the session
- keeps a secret on disk only while the command runs, readable only by its user, and never prints it
- replaces an outdated trusted host or pin instead of adding to it, and never turns the check off
- passes on the command's output and exit code

Setup and resume scripts may install a tool. They must not sign in to a service or call one, because they run in every session, before anyone has approved anything.

Creating, registering or storing a credential, or widening what one can reach, is its own plan entry with `shared: true`. It waits at the second gate in every mode, Auto included. In the ask, say which sessions and people receive the credential and everything it can reach. The helper and docs are a separate, unshared entry, so they can go ahead.

## State the limits

Say what the credential can reach, not what it is meant for. When a staging key also opens production, write that down, and say that only the written rule prevents it. When a narrower credential exists, plan it; a rule is the weakest guard.

Put one line in the root instruction file: the command to use, and which uses need approval. Put the rest in a runbook it links to:

- each credential's name, where it is stored, whose account it belongs to and what it reaches
- how to revoke or replace it, and how long access lasts after that
- the likely failure, with its exact error text and the fix

## Prove the fix

1. **It works from nothing.** Run it with local state set aside, such as an empty temporary home directory, and only the stored credentials. This is useful evidence, but it does not prove a new session.
2. **It refuses.** Trigger each refusal the fix promises, and capture the message: no environment given, credential missing, outdated trust. Set up the outdated case by leaving the old value in place, because a clean start hides that bug. Use a stand-in for the service when a refusal would otherwise need an ask-first call.
3. **It works in a new session.** Start one on the branch with the harness's own launcher; `harness-discovery` names it under `terms.delegate`, and the session needs its own workspace. A local branch may not be reachable from there. When the operation works here but no new session has run it, mark `access.works-fresh` `unknown`, and give the owner the one command to run after the push or merge. When it still fails, such as while a credential waits for the owner, it stays a `gap`.

Sessions that were already running may need a restart to receive a new credential. Say so in the hand-off.
