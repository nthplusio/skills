# Running digest

A running digest is a merged-PR digest whose window starts at a fixed time
and ends at each refresh, republished on an interval until the user stops
it: "since 7 AM, refresh every 30 minutes until I stop it." It is the
digest shape, not the inventory; the inventory is already a live snapshot.

## Set it up

1. Settle the start time, interval and destination in Step 0. Convert the
   start once to a UTC instant (Step 1) and keep it fixed for every refresh.
2. Build and publish the first digest as usual, with the running additions
   below. Keep the HTML source in a file that survives a paused or restarted
   session, and note the artifact's revision.
3. Schedule the refreshes with the harness's schedule facility. In Amp, load
   `building-schedules` and set a recurring schedule on this thread. Without
   a schedule facility, say so and offer manual refreshes instead.
4. Write the schedule prompt so a fresh wake-up needs nothing else: the
   repository, branch, fixed UTC start, the helper command with
   `"$SKILL_DIR"` resolved at run time rather than a versioned cache path,
   the artifact URL and source file, the refresh steps below, and how to
   stop. Tell the user how to stop it ("stop the digest") in the first reply.

## Running additions to the page

- **Subtitle:** the window as "<start> → <last refresh time> (last
  refresh)", in the user's time zone, and the interval: "Refreshes every
  30 minutes until stopped."
- **Refresh log:** a last `<h2>Refresh log</h2>` section with one line per
  refresh, oldest first: the time and the PR numbers added, or "no new
  merges." It holds no `<article>`, so the filter bar gives it no chip.

## Each refresh

1. Re-read the schedule prompt if the harness can, since the user may have
   changed it since the last wake-up.
2. Run `find_merged_prs.sh` from the fixed start to now. If it fails or
   exits 2, report that in one line and leave the artifact alone.
3. Find new PRs mechanically, not by eye: compare the script's numbers with
   the `data-num` values in the source file using `comm -23` on sorted lists.
4. For each new PR, run Step 3's enrichment, including the ticket lookup.
   Write it the way Step 4 and Step 5 say, under an existing theme heading or
   a new one. Housekeeping rows stay compact here too.
5. Recompute every tile from the full list the script just returned, never
   by adding this refresh's PRs to the old numbers. Hand-kept running sums
   drift: one session showed +11,636 / −5,875 for 31 PRs when GitHub said
   far more. The script's diffstat fields make this one command:

   ```bash
   jq '{prs: length, authors: (map(.author.login) | unique | length),
        additions: (map(.additions) | add // 0), deletions: (map(.deletions) | add // 0)}' merged.json
   ```

   Count tickets from the ticket IDs on the page's cards. Re-read the
   synthesis against the whole set, including its Needs action and Changes
   users will notice lists, and rewrite what no longer holds. Check any count or proportion it states against the data.
6. If the page has [deployment badges](deployments.md), rerun
   `check_deployed.sh` so new PRs get a badge for every environment.
7. Update the subtitle time and add a Refresh log line, even when nothing
   new merged, so the reader can tell the digest is still running.
8. Read the artifact's latest revision before publishing and pass it as the
   base. If someone else edited it, merge their change rather than
   overwriting it. Do not change the artifact's access.
9. Reply in one line when nothing changed. Otherwise, list the new PRs
   briefly and link the digest.

## Stop

When the user says stop, clear the schedule, add a final Refresh log line
("stopped at <time>"), change the subtitle to say the digest is no longer
refreshing, and publish once more. A digest that still says "refreshes every
30 minutes" after its schedule is gone misleads whoever opens it later.
