# Synthetic dossier: a platform team with 60 services

Everything here is invented for this eval.

- **Identity.** Every service has one ID in `catalog/services.yaml`. Deploys, alerts, feature flags, queues and incidents all store that ID. CI rejects an unknown ID (`ci/check_service_ids.py`).
- **The question.** The on-call runbook, `docs/oncall.md`, starts with "Which change upstream of the failing service landed in the last hour?" The incident log shows that on-call staff asked it in 31 of the last 40 incidents.
- **The chain.** An answer follows `calls`, `publishes to`, `consumes from` and `reads flag` from the failing service outward. Past causes sat between one and seven hops away.
- **The sources.** Deploys live in the release database, flags in the flag service, queue subscriptions in broker config, and calls in the trace store.
- **What was tried.** Last quarter the team added a `links` table and a recursive query (`sql/upstream.sql`). It works to three hops. Beyond that it runs past the 30-second limit, because shared queues fan out to most services. The team tuned the indexes twice (`docs/notes/upstream-query.md`).
- **The keeper.** The platform team owns the nightly job that fills `links` and is on call for it.
- **Past cases.** 22 of the 40 incidents have a written cause that names the change and the service.
- **Measured time.** Nobody has recorded how long the upstream search takes.
