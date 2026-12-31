<!-- orchestration-plan: decision-records-build f53331af853d9fd139b76cfd25b82d3163c3a55730ced31b2ab66a737e909475 -->
# Decisions become checked records any agent can look up

orchestrate the work

## Acceptance criteria

- A card can hold more than four options, and the owner can answer any of them by letter.
- For a card written after the upgrade, the recommendation cannot disagree with the options: it is a flag on one option with its reason inside, and no recommendation text is stored apart from the options. A card shown before the upgrade keeps the text the owner saw.
- A decision is written only through a template the tool checks: choice, approval, action, direction or decided. A form with several faults is refused with every fault named, and nothing is saved.
- Each decision is one script-written JSON file holding its card, ruling, tags, dependencies and supersession links, and every skill still reads one ledger per repository.
- A ruling and what it supersedes are recorded in one save, for a whole earlier decision or for a part of one named in a few words, and `trace` shows that history.
- An answer in the owner's own words is recorded with their words unchanged and one sentence for what now holds. Briefs quote that sentence as settled only after it is recorded as shown to the owner, with a link to where.
- The new lookups never print the whole ledger and never hide a match silently: `find`, `show`, `trace` and `for-task` each return at most 4,000 characters unless asked for more and say how many matches they left out. The skills stop telling agents to run `list` before every ask.
- A worker's brief gives each ruling as its question and what holds, and a brief already sent is not reported stale because the line format changed.
- A ledger changes format only through an explicit `migrate` command, which refuses while a card is claimed and leaves the printed text of every open card already shown byte-identical.
- A document or an active criterion that cites a superseded decision is reported with its file or criterion, its line and the replacement. A citation of a partly superseded decision is listed with the part named and does not fail the check.
- The lead cannot end a turn in which a ruling was recorded without giving that ruling a follow-up or a recorded reason that nothing follows. The recorder's existing `stop-check`, which the skill already requires before every stop, enforces it.
- The work adds no reading load: the words in every SKILL.md and reference file of `decision-needed` and `orchestrating-work` total no more than 10% above the 53,813 they hold on main today.
- Each pull request passes the repository's full verification, and agents following the changed orchestration skill do no worse on its trials than on main.

## Work

- cards (running): In the decision ledger script and the recorder's reply reader, let a card hold from two to twenty-six options, build its recommendation from one of its options, report every fault of a refused card at once, and record a ruling together with the whole decision it supersedes in one save. The stored ledger format and its schema version do not change.
  - A card with five options and a card with twelve options each save and print one letter per option, a to e and a to l, and the recorder's reply reader records a reply naming the last letter, such as D7e or D7l, as the last option and refuses a letter past the last option.
  - `add --recommend LETTER --because TEXT` stores a recommendation that begins with that letter and that option's own text; a letter naming no option, and a free-text `--recommendation` on a card with options, are each refused with nothing saved.
  - An `add` with two or more faults is refused once with every fault named, and the ledger file is byte-identical afterwards.
  - `answer D9 --supersedes D1` records the ruling and leaves D1 superseded by D9 after that one command, and refuses with nothing saved in each case where `supersede D1 --by D9` refuses.
  - A card's total word cap grows by 30 words for each option beyond the fourth, each option keeps its 30-word cap, and a card with four or fewer options is held to the caps it has today.
  - A ledger written before the change loads and saves with `schemaVersion` 7 and no new field, every card with six or fewer options that was already in a ledger prints byte-identical text before and after, and the five copies of decisions.py are byte-identical.
  - Each new regression test fails on the code before the change, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run `python3 -B -m unittest discover -s skills/scoussens-skills/decision-needed/evals` and the same for orchestrating-work, tracking-projects, consolidating-orchestration and pr-review-round, then `npm run verify`. For each new test, show it failing on the starting commit (for example with `git stash` or a worktree). By hand: save a twelve-option card in a scratch ledger, print it, and feed the reply reader a reply naming l.
- brief-lines (integrated): Make a worker's brief give each ruling as the decision's question and what now holds, in place of the bare reply, without any brief that was already issued being reported stale or changed because the line format changed.
  - A brief for a task that rests on a ruling answered with a bare letter contains that decision's question and the chosen option's text, and no line that gives only the letter.
  - A brief issued in the old line format, then read by the changed code, is not reported stale, is not refused at dispatch or completion, and still passes its verifier-change check.
  - After the change, a ruling that changes (a new answer, a veto or a supersession) still changes the criteria digest of a brief that cites it.
  - Each new regression test fails on the code before the change, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run `python3 -B -m unittest discover -s skills/scoussens-skills/orchestrating-work/evals`, then `npm run verify`. For each new test, show it failing on the starting commit. By hand: build a run from evals fixtures or evals/midrun.py, issue a brief with the starting commit's code, switch to the changed code and run `next` and `dispatch` on it.
  - Commit: b591fb05980eb3d2707d6fc1845bd9ef66dd4390
- trials-pr1 (pending): Run the orchestrating-work trials on pull request 1's merged branch and on main, and report each side's score per case so the lead can tell whether agents following the changed skill do worse.
  - Depends on: cards, brief-lines
  - The handoff gives, for each of the orchestrating-work trial cases, the result on the pull request's commit and on origin/main, the model and effort that ran them, and where results.json is.
  - Every case that the pull request's side fails and origin/main passes was repeated three times, and the handoff says how many of the three failed.
  - Verify: Read results.json and the saved replies; rerun `python3 scripts/trial.py grade --out /tmp/trial`.
- check-pr1 (pending): On pull request 1's merged branch, use the ledger script and the recorder as a lead and an owner would and try to break them: confirm the run criteria that pull request 1 delivers and every task criterion, that `npm run verify` passes, and that the trials show no drop against main.
  - Depends on: cards, brief-lines, trials-pr1
- monitor (running): Watch active handles for errors, stalls and missing reports.
- record-files (pending): Give the decision ledger script a second storage layout, one script-written JSON file per decision behind the same `load()`, and an explicit `migrate` command that is the only way a ledger moves to it. No stored field changes meaning in this task.
  - Depends on: cards, brief-lines
  - For every fixture ledger in the pack and for a generated ledger of 900 decisions, `load()` returns equal ledgers before and after `migrate`, and loading the 900-decision ledger from separate files takes under one second.
  - On a version 7 ledger, `add`, `edit`, `answer`, `supersede`, `consequence` and `render` each leave `schemaVersion` at 7 and create no per-decision JSON file; only `migrate` produces version 8.
  - `migrate` refuses, with the ledger byte-identical afterwards, while a card is claimed, and when the printed text of any open card already shown would differ; after a successful run every such card prints byte-identical text.
  - On a version 8 ledger a save rewrites only the changed decision's file, and two Git branches that each add a decision merge with a conflict on one file name; `check` on the resolved-wrong result names the files and the repair command.
  - The recorder's token changes after any ledger-changing command on a version 8 ledger and is unchanged by `card` and `notes`; the recorder's own tests pass against ledgers in both layouts.
  - Each new regression test fails on the starting commit, the five copies of decisions.py are byte-identical, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run each skill's unittest discovery for the five skills that ship decisions.py, then `npm run verify`. By hand: copy a fixture ledger to a scratch directory, run `migrate`, diff `list --json` before and after, claim a card in a scratch run and confirm `migrate` refuses, and make two scratch branches that each add a decision and merge them.
- forms (pending): Add the version 8 record fields and make `new` and `submit` the way a decision is written: an agent fills a JSON form for one of five templates, and the script checks all of it, reports every fault at once and saves nothing on a fault. On a version 8 ledger the recommendation is a flag on one option and no recommendation text is stored.
  - Depends on: record-files
  - `submit` refuses, naming every fault in one refusal and leaving the ledger byte-identical: a form with two recommended options, an option without `then`, a `choice` with one option, and a form with all three faults at once.
  - Each of the five templates has a form that `new` prints and `submit` accepts once filled, and for each a form missing a part its template requires is refused with that part named.
  - On a version 8 ledger a submitted choice stores no recommendation text: its card's recommendation line is built from the flagged option's `text` and `because`, and editing that option's text before the card is shown changes the printed recommendation with it.
  - `answer` on a version 8 ledger stores the chosen option's position and sets `holds` to that option's text; `--supersedes-part OLD PART` records the link in the same save, OLD stays in force, and a part given without a name is refused.
  - On a version 7 ledger `submit` saves a choice in today's shape, each option stored as its text followed by its `then`, with `schemaVersion` still 7, and a form using `tags`, `supersedes_part` or `in_example` is refused with a message naming `migrate`.
  - `migrate` on a ledger holding a letter-led recommendation, a recommendation naming no option, a shown open card and an answered card produces the flag, `no_recommendation`, byte-identical printed text for the shown card, and `ruling.choice` with `holds`, in that order of cases.
  - Each new regression test fails on the starting commit, the five copies of decisions.py are byte-identical, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run each skill's unittest discovery for the five skills that ship decisions.py, then `npm run verify`. By hand in a scratch directory: `new --template choice`, fill it wrongly three ways and read the refusal, fix it, `submit`, print the card, answer it, and repeat on a version 7 copy of the same ledger.
- own-words (pending): Record an owner's answer given in their own words without rewriting it: the words are kept unchanged, the lead adds one sentence for what now holds, that sentence is shown to the owner once, and a worker's brief quotes it as settled only after that showing is recorded.
  - Depends on: forms
  - After `answer D3 --choice other --words W --holds H --where L` on a version 8 ledger, the record holds W byte for byte, `holds` is H, the decision is not in force, and the command printed the line to show the owner.
  - A brief generated while D3 is unconfirmed gives W and marks the reading unconfirmed; after the showing is recorded a new brief gives the question, `Holds:` H and the link, and the earlier brief is reported stale.
  - A task that waits on D3 is not launchable until the showing is recorded, and a veto of the sentence returns D3 to waiting for a new `holds`.
  - `--holds` of two sentences or more than 40 words is refused with nothing saved, and `--choice other` on a version 7 ledger is refused with a message naming `migrate`.
  - Each new regression test fails on the starting commit, the five copies of decisions.py are byte-identical, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run the unittest discovery for decision-needed and orchestrating-work, then `npm run verify`. By hand: in a scratch run answer a card in the owner's own words, generate a brief with `quality.py brief`, record the showing, and generate it again.
- callers (pending): Move every caller, fixture, trial and instruction in the pack from `add` and its flags to `new` and `submit`, then remove `add`, so a template the tool checks is the only way a decision is written.
  - Depends on: own-words
  - `decisions.py add` exits non-zero with a message naming `new` and `submit`, and no file in the pack outside tests of that refusal invokes it.
  - Every script in the pack that records a decision does so through `submit`, and the unittest suites of all skills that ship decisions.py pass.
  - No SKILL.md or reference file in the pack shows an `add` command or a free-text `--recommendation`, and the handoff gives the two skills' word counts before and after, with the total no higher than at the starting commit.
  - Each new regression test fails on the starting commit, the five copies of decisions.py are byte-identical, and `npm run verify` exits 0 on the task's head commit.
  - Verify: `rg -n 'decisions.py add|"add"' skills scripts` and read each hit; run every skill's unittest discovery and `npm run verify`; count words with `cat &lt;files> | wc -w`.
- trials-pr2 (pending): Run the orchestrating-work and decision-needed trials on pull request 2's merged branch and on main, and report each side's score per case so the lead can tell whether agents following the changed skills do worse.
  - Depends on: callers
  - The handoff gives, for each trial case of each skill run, the result on the pull request's commit and on origin/main, the model and effort that ran them, and where results.json is.
  - Every case that the pull request's side fails and origin/main passes was repeated three times, and the handoff says how many of the three failed.
  - Verify: Read results.json and the saved replies; rerun `python3 scripts/trial.py grade --out /tmp/trial`.
- check-pr2 (pending): On pull request 2's merged branch, write, show, answer and migrate decisions as a lead and an owner would and try to break them: confirm run criteria 2, 3, 4, 6 and 9, every criterion of the tasks it covers, that `npm run verify` passes and that the trials show no drop against main.
  - Depends on: record-files, forms, own-words, callers, trials-pr2
  - The handoff gives a verdict with the command run and what it printed for run criteria 2, 3, 4, 6 and 9 and for every criterion of record-files, forms, own-words and callers, on the commit named in the brief.
  - The handoff reports the result of `npm run verify` on that commit, the trial results against main, and the word total of the two skills against 53,813.
  - The handoff names each case tried beyond the workers' own tests, including an interrupted migration, a hand-edited record and an older script copy reading a version 8 ledger, with what happened in each.
- lookups (pending): Add bounded lookups to the ledger script, `find`, `show`, `trace` and `for-task`, so no agent needs to print the whole ledger, and stop the skills telling agents to run `list` before every ask.
  - Depends on: callers
  - On a generated ledger of 900 decisions, `find`, `show`, `trace` and `for-task` each print at most 4,000 characters by default, and each one that leaves a match out says how many it left out.
  - `trace` on a decision with one part superseded names the part, the later decision and what now holds, and reports the decision as in force; on a wholly superseded decision it names the replacement.
  - `find --tag T` lists every in-force decision tagged T or counts the ones it left out, and lists no superseded decision without `--all`.
  - `for-task RUN/TASK` lists the decisions that block the task and those the run's plan names, and `review-decisions` lists the cited decisions and three closest by text of a newly answered decision under `reconsider`.
  - No SKILL.md or reference file in decision-needed or orchestrating-work tells an agent to run `list` or read the whole ledger before an ask, and the handoff gives the two skills' word counts before and after, with the total no higher than at the starting commit.
  - Each new regression test fails on the starting commit, the five copies of decisions.py are byte-identical, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run the unittest discovery for the five skills that ship decisions.py and `npm run verify`. By hand: build the 900-decision ledger with the test generator and run each lookup, measuring `wc -c`.
- brief-snapshot (pending): Make a worker's brief carry the text of the decisions its task needs, found by `for-task`, in a snapshot that goes stale only when a decision it quotes changes, and let a worker propose a decision in its handoff for the lead to record or reject.
  - Depends on: lookups
  - A brief for a task with a tagged blocking decision carries that decision's question and what holds in a snapshot outside the criteria block, capped at 4,000 characters with the left-out count.
  - After a new ruling under the same tag that supersedes none of the quoted decisions, the sent brief is still reported current; after a ruling that supersedes a quoted decision, or a named part of one, it is reported stale and names the decision.
  - A brief issued before this change is reported current afterwards.
  - A handoff with a `Decisions:` section makes each proposal appear in the lead's review list after `complete`, and the ledger's files are byte-identical before and after `complete`.
  - Each new regression test fails on the starting commit, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run the unittest discovery for orchestrating-work and `npm run verify`. By hand in a scratch run: issue a brief, answer an unrelated card under the same tag, check the brief; supersede the quoted decision, check again.
- trials-pr3 (pending): Run the orchestrating-work and decision-needed trials on pull request 3's merged branch and on main, and report each side's score per case so the lead can tell whether agents following the changed skills do worse.
  - Depends on: brief-snapshot
  - The handoff gives, for each trial case of each skill run, the result on the pull request's commit and on origin/main, the model and effort that ran them, and where results.json is.
  - Every case that the pull request's side fails and origin/main passes was repeated three times, and the handoff says how many of the three failed.
  - Verify: Read results.json and the saved replies; rerun `python3 scripts/trial.py grade --out /tmp/trial`.
- doc-check (pending): Report every document and every active criterion that cites a superseded decision, with where it is and what replaced it, so a design or a plan cannot quietly rest on a decision that no longer holds.
  - Depends on: brief-snapshot
  - `check --docs` exits 1 on a document citing a wholly superseded decision and prints the file, the line and the replacement; it exits 0 when the only citations are of decisions in force.
  - A citation of a partly superseded decision is listed with the part and the later decision and the exit code stays 0; `D12.1`, `ID12` and a line that also names the replacement produce no failure.
  - With an active criterion citing a superseded decision, `next` names the criterion's id and the replacement, and the notice clears once the criterion is amended.
  - Each new regression test fails on the starting commit, the five copies of decisions.py are byte-identical, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run the unittest discovery for the five skills that ship decisions.py and `npm run verify`. By hand: write a scratch docs folder with one citation of each kind and run `check --docs` on it.
- ruling-follow-up (running): Make the recorder's `stop-check` refuse to let the lead end a turn in which an owner's ruling was recorded until that ruling has a follow-up or a recorded reason that nothing follows.
  - After `reply-card` records an owner's ruling, `stop-check` exits 1 with verdict `continue`, names the decision and prints the `consequence` commands that clear it.
  - After `consequence ID --kind work --task RUN/TASK`, and separately after `consequence ID --kind none --what WHY`, the same `stop-check` no longer refuses on that ruling.
  - A ruling recorded before the last `resume`, a ruling in the ledger that this run did not record, a veto and a deferral each leave `stop-check` unrefused on this rule.
  - The words in orchestrating-work's SKILL.md and references/*.md total no more than at the starting commit.
  - Each new regression test fails on the starting commit, and `npm run verify` exits 0 on the task's head commit.
  - Verify: Run `python3 -B -m unittest discover -s skills/scoussens-skills/orchestrating-work/evals` and `npm run verify`. By hand in a scratch run built with the test helpers: record a ruling, run `stop-check`, record each kind of follow-up, run it again.
- trials-final (pending): Run the orchestrating-work and decision-needed trials on pull request 4's merged branch and on main, and report each side's score per case so the lead can tell whether agents following the changed skills do worse.
  - Depends on: doc-check, ruling-follow-up
  - The handoff gives, for each trial case of each skill run, the result on the pull request's commit and on origin/main, the model and effort that ran them, and where results.json is.
  - Every case that the pull request's side fails and origin/main passes was repeated three times, and the handoff says how many of the three failed.
  - Verify: Read results.json and the saved replies; rerun `python3 scripts/trial.py grade --out /tmp/trial`.
- check-final (pending): On the head of pull request 4, which holds all four pull requests, use the ledger script and the recorder as a lead, a worker and an owner would across one small invented run, and try to break them: confirm all thirteen run criteria, every task criterion not already confirmed by an earlier check on unchanged code, that `npm run verify` passes, and that the trials show no drop against main.
  - Depends on: cards, brief-lines, trials-pr1, record-files, forms, own-words, callers, trials-pr2, lookups, brief-snapshot, trials-pr3, doc-check, ruling-follow-up, trials-final
  - The handoff gives a verdict with the command run and what it printed for each of the thirteen run criteria on the head commit of pull request 4, and names that commit.
  - The handoff reports the result of `npm run verify` on that commit, the trial results against main, and the word total of the two skills against the 59,194 that criterion 12 allows.
  - The handoff says, for each of the four pull requests, which checkboxes in docs/plans/decision-records.md hold and which do not.

## Outcomes

- O1 · current (planned) · R1, A1 · A card takes any number of options, laid out readably, and the owner answers any of them by letter · cards, check-pr1
- O2 · current (planned) · R5 · One answer command records a ruling and the whole decision it supersedes · cards, check-pr1
- O3 · upcoming (planned) · R8 · A brief gives each ruling as its question and what holds, and briefs already sent stay current · brief-lines, check-pr1 · waits on cards, trials-pr1
- O4 · upcoming (planned) · R13 · Pull request 1 is open with full verification passing and trials no worse than main · trials-pr1, check-pr1 · waits on cards, trials-pr1
- O5 · upcoming (planned) · R2 · The recommendation is a flag on one option with its reason inside (pull request 2: option objects in schema 8) · forms, check-pr2 · waits on record-files, forms, own-words, callers, trials-pr2
- O6 · upcoming (planned) · R3, A3 · Every decision is written through one of five checked templates with `new` and `submit` (pull request 2) · forms, callers, check-pr2 · waits on record-files, own-words, forms, callers, trials-pr2
- O7 · upcoming (planned) · R4, A4 · Each decision is one script-written JSON file behind the same `load()`, with a token over the records (pull request 2) · record-files, check-pr2 · waits on cards, record-files, forms, own-words, callers, trials-pr2
- O8 · upcoming (planned) · R6 · An answer in the owner's own words is kept verbatim with one `holds` sentence shown once (pull request 2) · own-words, check-pr2 · waits on forms, record-files, own-words, callers, trials-pr2
- O9 · upcoming (planned) · R9 · A ledger changes format only through an explicit `migrate`, rehearsed on the copy (pull request 2) · record-files, forms, check-pr2 · waits on cards, record-files, forms, own-words, callers, trials-pr2
- O10 · upcoming (planned) · R7, A2 · Bounded lookups `find`, `show`, `trace` and `for-task`, with partial supersession traced (pull request 3) · lookups, brief-snapshot, check-final · waits on callers, lookups, cards, trials-pr1, record-files, forms, own-words, trials-pr2, brief-snapshot, trials-pr3, doc-check, ruling-follow-up, trials-final
- O11 · upcoming (planned) · R10 · `check --docs` reports citations of superseded decisions (pull request 4) · doc-check, check-final · waits on brief-snapshot, cards, trials-pr1, record-files, forms, own-words, callers, trials-pr2, lookups, trials-pr3, doc-check, ruling-follow-up, trials-final
- O12 · current (planned) · R11 · `stop-check` holds the lead until a new ruling has a follow-up or a recorded 'nothing follows' (pull request 4) · ruling-follow-up, check-final
- O13 · upcoming (planned) · R12 · The two skills' reading load on the last pull request's head is within 10% of main · callers, lookups, check-final · waits on own-words, callers, cards, trials-pr1, record-files, forms, trials-pr2, lookups, brief-snapshot, trials-pr3, doc-check, ruling-follow-up, trials-final
- O14 · upcoming (planned) · R5 · A ruling supersedes a named part of an earlier decision in the same save, and `trace` shows that history (pull requests 2 and 3) · forms, lookups, check-final · waits on record-files, callers, cards, trials-pr1, forms, own-words, trials-pr2, lookups, brief-snapshot, trials-pr3, doc-check, ruling-follow-up, trials-final
- O15 · upcoming (planned) · R13 · Pull requests 2, 3 and 4 are open with full verification passing and trials no worse than main · trials-pr2, trials-pr3, trials-final, check-pr2, check-final · waits on callers, brief-snapshot, doc-check, ruling-follow-up, record-files, forms, own-words, trials-pr2, cards, trials-pr1, lookups, trials-pr3, trials-final

## Decisions

- D74: answered · Replace your 14 December ruling that every skill uses one decisions file, so that each decision becomes its own file under one ledger per repository?
- D75: standing · A card's total word cap grows by 30 words for each option beyond the fourth; every field and option keeps its own cap.
- D76: open · Will you allow me to push this run's pull request branches to nthplusio/skills?
- D77: open · Will you allow me to open this run's pull requests on nthplusio/skills?
- D78: standing · A ledger changes format only through an explicit migrate command; until it runs, the upgraded script reads and writes the ledger in today's single-file format.
- D79: standing · Once each decision is its own file, a new decision takes its number by creating that file, and check names the command that repairs a number two branches both took.

[Decision ledger](../../.nthplusio-skills/decisions.json)

## Planning coverage

- A1 · How a card with more than six options is laid out · research: cards
- A2 · How `find` ranks decisions that match · research: lookups
- A3 · The names of new flags and fields beyond those the plan gives · research: forms
- A4 · How the recorder's token is computed once entries are separate files · research: record-files
- R1 · A card can hold more than four options, and the owner can answer any of them by letter. · decision: D75
- R2 · For a card written after the upgrade, the recommendation cannot disagree with the options: it is a flag on one option with its reason inside, and no recommendation text is stored apart from the options. A card shown before the upgrade keeps the text the owner saw. · research: forms
- R3 · A decision is written only through a template the tool checks: choice, approval, action, direction or decided. A form with several faults is refused with every fault named, and nothing is saved. · research: forms
- R4 · Each decision is one script-written JSON file holding its card, ruling, tags, dependencies and supersession links, and every skill still reads one ledger per repository. · decision: D74
- R5 · A ruling and what it supersedes are recorded in one save, for a whole earlier decision or for a part of one named in a few words, and `trace` shows that history. · research: forms
- R6 · An answer in the owner's own words is recorded with their words unchanged and one sentence for what now holds. Briefs quote that sentence as settled only after it is recorded as shown to the owner, with a link to where. · research: own-words
- R7 · The new lookups never print the whole ledger and never hide a match silently: `find`, `show`, `trace` and `for-task` each return at most 4,000 characters unless asked for more and say how many matches they left out. The skills stop telling agents to run `list` before every ask. · research: lookups
- R8 · A worker's brief gives each ruling as its question and what holds, and a brief already sent is not reported stale because the line format changed. · fact: handoffs/brief-lines.1.md: each issued brief records blockFormat 2 and a brief without it is compared in the old wording; seven tests cover it at 07df1ba
- R9 · A ledger changes format only through an explicit `migrate` command, which refuses while a card is claimed and leaves the printed text of every open card already shown byte-identical. · decision: D78
- R10 · A document or an active criterion that cites a superseded decision is reported with its file or criterion, its line and the replacement. A citation of a partly superseded decision is listed with the part named and does not fail the check. · research: doc-check
- R11 · The lead cannot end a turn in which a ruling was recorded without giving that ruling a follow-up or a recorded reason that nothing follows. The recorder's existing `stop-check`, which the skill already requires before every stop, enforces it. · research: ruling-follow-up
- R12 · The work adds no reading load: the words in every SKILL.md and reference file of `decision-needed` and `orchestrating-work` total no more than 10% above the 53,813 they hold on main today. · research: callers
- R13 · Each pull request passes the repository's full verification, and agents following the changed orchestration skill do no worse on its trials than on main. · settled: The repository fixes the checks: npm run verify and the trial.py steps in distribution/agent-evaluation.md
