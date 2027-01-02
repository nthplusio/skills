<!-- orchestration-result: decision-records-build -->
# Decisions become checked records any agent can look up

## Result

Cancelled: the owner cancelled goal `decision-records-build-20261231T000254` on 1 January 2027 (message `M-035P1cpgs5dAQeS9rBkSmZ`, 21:55 UTC) to close the run's records after the work had been built, checked and merged into one pull request. This page claims neither acceptance nor delivery of the goal.

The work itself is complete and on main. An agent now writes a decision by filling one of five forms that the ledger script checks, and a card holds from two to twenty-six options with its recommendation as a flag on one of them. After `migrate`, each decision is its own JSON file behind one ledger per repository. Agents look decisions up with `find`, `show`, `trace` and `for-task` instead of reading the whole ledger, and a worker's brief quotes each ruling as its question and what holds. The recorder holds a lead until a new ruling has a follow-up, and `check --docs` reports a document that still cites a superseded decision.

The owner added four things during the run, and all were built: fixes for recorder defects the run met, readers that work outside Amp, authority from the kickoff answers in place of typed permission lines, and two small fixes for another run that were merged to main on their own.

The owner's last ruling, D121b ("accept all nine and close now", message `M-035Oz3wADA4XIZXYD41Cfu`), accepted nine findings as known limits. The recorder could not take that ruling from this harness as a limitation, so the nine are recorded as deferred and the owner cancelled the goal to close it. Nothing was abandoned half built. No decision is open. Two planning questions, how a card with more than six options is laid out and how `find` ranks its matches, were left to the final check and have no recorded answer of their own.

## Criteria and evidence

The run's own quality record holds no passing check for any criterion, because the recorder refused to record one while an earlier ruling's link was refused. The verdicts below are those of the independent final check, a separate verifier, on commit `369c872635587196c510405e261e31f1588eda17`. Its handoff gives the command and output for each.

- R1, a card can hold more than four options and the owner answers any by letter: met. A six-option card printed (a) to (f), the reply `D1f` recorded the sixth option, and `D1g` was refused.
- R2, the recommendation cannot disagree with the options: met. The record stores no recommendation text, only a flag on one option, and a card shown before `migrate` kept the text the owner saw.
- R3, a decision is written only through a checked template: met. `submit` saved one decision through each of the five templates, a form with three faults was refused once with all three named and nothing saved, and `add` and a flags-only `import` were refused.
- R4, one JSON file per decision behind one ledger: met. Five saves produced five record files under one `decisions.json`, which the recorder, `quality.py` and `decisions.py` all read.
- R5, a ruling and what it supersedes are recorded in one save: met, for a whole decision and for a named part, and `trace` showed both.
- R6, an answer in the owner's own words is kept unchanged: met. The words were kept byte for byte, and a brief quoted the sentence for what holds only after it was recorded as shown.
- R7, the lookups are bounded and never hide a match silently: met. On 318 records each of the four commands printed under 4,000 characters and said how many matches it left out, and the skill no longer tells agents to run `list` before asking.
- R8, a brief gives each ruling as its question and what holds: met. A brief written by the script on main was not reported stale after the change or after `migrate`.
- R9, a ledger changes format only through `migrate`: met. Seven other commands left a version 7 ledger at version 7, `migrate` refused while a card was claimed, and each open shown card printed byte-identical text afterwards.
- R10, a citation of a superseded decision is reported: met, with file, line and replacement, and a citation of a partly superseded decision was listed without failing the check.
- R11, the lead cannot end a turn on a ruling with no follow-up: met. `stop-check` refused until each ruling had a follow-up or a recorded reason that nothing follows.
- R12, no more than 10% more reading: met. The two skills hold 54,991 words against 53,813 on main, 2.2% more.
- R13, full verification passes and trials are no worse than main: met. `npm run verify` exited 0 three ways on that commit (2,432 tests), and the orchestrating-work trials passed 22 of 28 case-runs on each side with Haiku 5.5 as the lead.

Of 88 task criteria the final check was asked to confirm, it judged 77 met, 8 met with a named exception and 3 not checked. The exceptions are the nine limits under Follow-ups. The three not checked are `restack-pr4.4`, `pr2-grader-v8.2` and `trials-pr1-sonnet.1`: the verifier did not hold those handoffs.

Gaps:

- The run recorded 40 defects. One was rejected with contrary evidence, 32 are linked to a repair the final check confirmed on that commit, and 7 are deferred. None has a recorded proof, for the reason above.
- No independent check ran after the final one. Pull request 187, which ported the review-round evidence work onto the new records, passed `npm run verify` (2,508 tests, 4 skipped) and CI, and nothing more. The same holds for the two merges of main into the branch before it landed, which brought in a new skill and a monitor change to the recorder.
- No agent trials ran after pull request 187's text changes or on main after the merge. `decision-needed` has no trials at all, so no trial says whether agents following that changed skill do worse.
- `migrate` was rehearsed on a private copy of a large ledger by the lead. The verifier could not read that copy and checked on its own ledgers.

## Delivery

- Verified locally: `npm run verify` on `369c872` (final check, three runs), on `a462b10` (pull request 187's head) and on `552df24`, the head that went to main (2,533 tests, 4 skipped).
- Integrated by the lead under the owner's ruling D83a: pull requests 181, 182 and 183 were merged into the branch of pull request 180, each after its independent check and CI passed.
- Merged by the owner into the branch of pull request 179: pull request 180 (`417e686`) and pull request 187 (`540b3b6`). CI passed on `540b3b6`.
- Merged by the owner into main: pull request 185, the quick-reply reader fix (`4fca2f7`), and pull request 186, the unbound-title fix (`937f564`).
- Merged into main on 2 January 2027 at the owner's word: pull request 189, the ledger through D121, went into the branch of pull request 179 (`2dfbfbd`), and pull request 179 went into main (`2ea42b3`) after main was merged into it twice and CI passed on `552df24`.
- Not on main: this page and the two decision records it links, which their own pull request carries.
- Not released: no release of the pack was made or observed.
- This repository's own ledger is still version 7. `migrate` has not been run on it.

## Follow-ups

- The owner reviews the two decision records this page links and merges the pull request that carries them.
- D121.2, open: record the nine findings as accepted limits once a recorder can take an owner's limit from this harness. The notes of D121 list all nine with the way out for each. Three follow from D117a (a lead's plan edit or local branch move can publish unchecked work), three are rare states with a documented exit (a launched title whose brief is lost, an answer dropped by `migrate --merge`, a finished task rerun after an upgrade), and three are in the permission checks (a push to a branch listed as off limits is not refused, an option's wording can contradict the grant it carries, and work the lead records as integrated can be pushed before its check).
- The recorder cannot link an owner's letter that has words after it, or a reply to a card it did not store word for word. Those two refusals kept this run from closing as delivered or as accepted with limits. It also cannot confirm delivery of two cards this run claimed (D75, D76), so its stop check still refuses. Owner: whoever next works on the recorder. Next check: a run on this harness that closes as delivered.
- The three task criteria not checked need their handoffs given to a verifier.
- Run the orchestrating-work and pr-review-round trials on main before release, and give `decision-needed` a `trials.py`.
- Seven advisories from the final check are deferred. Four concern when an unbound title binds, and three restate the gaps above.
- Decide when to run `migrate` on this repository's ledger.
- Two verifier conversations of the run stay open because their scenario scripts and logs are saved nowhere else, and the lead role is not released.

## Decisions

- D74: answered ADR [Keep each decision as its own checked record](../adr/0006-decision-records.md) · The owner answered (a): one ledger per repository and one file per decision, replacing the 14 December ruling that every skill uses one decisions file.
- D75: standing local · A card's total word cap grows by 30 words for each option beyond the fourth; every field and option keeps its own cap.
- D76: superseded local · Replaced by D80, one card for all three permissions. It asked to push the pull request branches of this run.
- D77: withdrawn local · Withdrawn into D80. It asked to open the pull requests of this run.
- D78: standing ADR [Keep each decision as its own checked record](../adr/0006-decision-records.md) · A ledger changes format only through an explicit migrate command; until it runs, the upgraded script reads and writes the ledger in today's single-file format.
- D79: standing local · Once each decision is its own file, a new decision takes its number by creating that file, and check names the command that repairs a number two branches both took.
- D80: withdrawn local · Withdrawn: the owner gave the push and open permissions in typed lines, and the lead set the records folder itself under D82.
- D81: standing local · The approval form takes two or more options, each an exact sentence with no then, so a launch-limit or requirement card can offer a third exact choice.
- D82: standing local · This run keeps its records in .amp/in/orb-backup, the folder the skill names for this host, so pushing and closing finished workers stop waiting on a third permission line.
- D83: answered ADR [Take the kickoff answers as a run's authority](../adr/0007-run-authority.md) · The owner answered (a): the lead merged pull requests 181 to 183 into the branch of 180 as each passed its check and CI, and built the recorder fix that ends typed permission lines.
- D84: vetoed local · Vetoed by the owner: no worker closes without a records folder. D89 withdrew the closing change.
- D85: standing local · A harness's own adapter counts as a conversation reader, and a transfer of the lead role decides the reader again without ever loosening the run.
- D86: standing local · In a run with no conversation reader, goal approval still rests on the lead's word, as before this work, and the run now says so wherever it reports.
- D87: standing local · On a version 8 ledger, import saves a decision only from a checked form with its ruling and date, and a version 7 ledger keeps import as it is.
- D88: standing ADR [Keep each decision as its own checked record](../adr/0006-decision-records.md) · A project with no ledger starts at version 8 with its first saved decision, and migrate stays the only way an existing ledger changes format.
- D89: standing local · A run with no records folder closes no worker; the closing change is withdrawn, and the lead sets the folder itself with one command, as ruling D83a allows.
- D90: standing local · A run whose harness names an adapter file or adapter fact that cannot be used refuses to take the lead's word until it is fixed or no longer named.
- D91: standing local · D88 stands, and tracking-projects and pr-review-round move to checked forms wherever the ledger is version 8 or does not exist yet.
- D92: standing ADR [Take the kickoff answers as a run's authority](../adr/0007-run-authority.md) · A push on the kickoff answers carries only this run's integrated work to one of its own branches, and a stack merge only commits inside one a passed check named.
- D93: standing ADR [Take the kickoff answers as a run's authority](../adr/0007-run-authority.md) · Widening a run's authority after kickoff needs a recorded owner answer, a cancelled goal authorizes nothing, and merge CI evidence must identify results for the commit merged.
- D94: standing local · A host-written note between a card and the owner's reply still means showing the card again, because the quick-reply fix leaves the card reader unchanged.
- D95: standing local · The quick-reply reader fix is also opened as its own small pull request against main, so a blocked run need not wait for the four-part stack.
- D96: standing local · The recorder proves what a push brings at the push and takes a task's starting commit as the lead states it; a false start stays unchecked.
- D97: standing local · A second-level run's inherited permissions follow the run above at every push, open and merge, and the recorder takes a lead's handle as stated.
- D98: standing local · A second-level run keeps no copy of what it inherits: every command reads the run above each time, with its prohibitions and pauses, or inheritance is removed.
- D99: standing local · Import takes only a checked form on a version 7 ledger too; this replaces the version 7 half of D87.
- D100: standing local · An owner's prohibition in the run above also refuses a grant or answer recorded in the run below for the same action and target.
- D101: standing local · Authority from a run above counts only in a run whose goal was created under that run; a goal the owner started keeps only the owner's own answers and grants.
- D102: standing local · Recording a task's work and pushing it to a branch of the run is integration; a push that brings a pull request's head to its base branch is a merge.
- D103: standing local · When the run above would refuse its own push for a pause or prohibition, the run below refuses too, also after the owner edits the message that released it.
- D104: answered local · The owner answered (a): the unbound-title fix was built in this run as its own pull request against main, number 186, with an independent check.
- D105: standing local · An edited kickoff answer in the run above stops the run below the same way an edited release does, through what the run above noticed.
- D106: standing local · The recorder keeps a pull request's base branch when it is opened, so a push bringing that pull request's head to its base is refused as a merge.
- D107: standing local · A version 7 ledger with records beside it is an unfinished migration: no command saves to it until migrate is repeated.
- D108: standing local · A task removed from the plan that returns with an unchanged entry keeps its recorded result; today a plan sync there and back clears it.
- D109: standing local · A push to a task's own branch counts as that task's work only for what its worker handed off; a commit the lead records with integrate does not.
- D110: standing local · An unbound title that cannot be bound is released with its witnessed start kept: the start stays counted, the worker stays on record, the task is not marked started.
- D111: standing local · A push to a pull request's recorded base is a merge when it brings any of that pull request's commits, also when another run of the goal opened it.
- D112: standing local · An opening records its head commit and each later head; a push bringing any commit under those heads to the base is a merge, wherever the branch points now.
- D113: standing local · A run below stops when any run of the goal above has noticed an owner's edited answer, not only the run it is tied to.
- D114: standing local · Plain migrate refuses when a record beside a version 7 file holds something migrate would not write from it, and names migrate --merge.
- D115: standing local · An opening counts every commit the run's records hold for its head branch, also from before it, so a head moved back first cannot reach the base by push.
- D116: standing local · An opening keeps the plan's base branches as they were when it was recorded; a later plan edit does not change which commits count as the pull request's.
- D117: answered ADR [Take the kickoff answers as a run's authority](../adr/0007-run-authority.md) · The owner answered (a): the merge check stops at mistakes and takes plan edits and local branch moves by the lead as its word.
- D118: standing local · A pull request head its worker replaced, which the host no longer serves, stops blocking pushes to that pull request's base.
- D119: standing local · Pull request 4 takes in main and the unbound-title fix of pull request 186 before the final check runs.
- D120: standing local · The final check replaces the two per-pull-request checks instead of both running again.

[Decision ledger](../../.nthplusio-skills/decisions.json)
