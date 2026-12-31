<!-- orchestration-plan: decision-records-build 79769575afb2b98b41803450b0e0d96f8c0bfa8456e060e35204a3fb9e14eded -->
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

## Outcomes

- O1 · current (planned) · R1, A1 · A card takes any number of options, laid out readably, and the owner answers any of them by letter · cards, check-pr1
- O2 · current (planned) · R5 · One answer command records a ruling and the whole decision it supersedes · cards, check-pr1
- O3 · upcoming (planned) · R8 · A brief gives each ruling as its question and what holds, and briefs already sent stay current · brief-lines, check-pr1 · waits on cards, trials-pr1
- O4 · upcoming (planned) · R13 · Pull request 1 is open with full verification passing and trials no worse than main · trials-pr1, check-pr1 · waits on cards, trials-pr1
- O5 · remaining (blocked) · R2 · The recommendation is a flag on one option with its reason inside (pull request 2: option objects in schema 8) · waits on D74
- O6 · remaining (blocked) · R3, A3 · Every decision is written through one of five checked templates with `new` and `submit` (pull request 2) · waits on D74
- O7 · remaining (blocked) · R4, A4 · Each decision is one script-written JSON file behind the same `load()`, with a token over the records (pull request 2) · waits on D74
- O8 · remaining (blocked) · R6 · An answer in the owner's own words is kept verbatim with one `holds` sentence shown once (pull request 2) · waits on D74
- O9 · remaining (blocked) · R9 · A ledger changes format only through an explicit `migrate`, rehearsed on the copy (pull request 2) · waits on D74
- O10 · remaining (blocked) · R7, A2 · Bounded lookups `find`, `show`, `trace` and `for-task`, with partial supersession traced (pull request 3) · waits on D74
- O11 · remaining (blocked) · R10 · `check --docs` reports citations of superseded decisions (pull request 4) · waits on D74
- O12 · remaining (blocked) · R11 · `stop-check` holds the lead until a new ruling has a follow-up or a recorded 'nothing follows' (pull request 4) · waits on D74
- O13 · remaining (blocked) · R12 · The two skills' reading load on the last pull request's head is within 10% of main · waits on D74

## Decisions

- D74: open · Replace your 14 December ruling that every skill uses one decisions file, so that each decision becomes its own file under one ledger per repository?
- D75: standing · A card's total word cap grows by 30 words for each option beyond the fourth; every field and option keeps its own cap.
- D76: open · Will you allow me to push this run's pull request branches to nthplusio/skills?
- D77: open · Will you allow me to open this run's pull requests on nthplusio/skills?

[Decision ledger](../../.nthplusio-skills/decisions.json)

## Planning coverage

- A1 · How a card with more than six options is laid out · research: cards
- A2 · How `find` ranks decisions that match · decision: D74
- A3 · The names of new flags and fields beyond those the plan gives · decision: D74
- A4 · How the recorder's token is computed once entries are separate files · decision: D74
- R1 · A card can hold more than four options, and the owner can answer any of them by letter. · decision: D75
- R2 · For a card written after the upgrade, the recommendation cannot disagree with the options: it is a flag on one option with its reason inside, and no recommendation text is stored apart from the options. A card shown before the upgrade keeps the text the owner saw. · decision: D74
- R3 · A decision is written only through a template the tool checks: choice, approval, action, direction or decided. A form with several faults is refused with every fault named, and nothing is saved. · decision: D74
- R4 · Each decision is one script-written JSON file holding its card, ruling, tags, dependencies and supersession links, and every skill still reads one ledger per repository. · decision: D74
- R5 · A ruling and what it supersedes are recorded in one save, for a whole earlier decision or for a part of one named in a few words, and `trace` shows that history. · settled: The approved plan fixes the command as answer ID --supersedes OLD, refusing wherever supersede refuses; the part-of-a-decision half waits with pull request 2
- R6 · An answer in the owner's own words is recorded with their words unchanged and one sentence for what now holds. Briefs quote that sentence as settled only after it is recorded as shown to the owner, with a link to where. · decision: D74
- R7 · The new lookups never print the whole ledger and never hide a match silently: `find`, `show`, `trace` and `for-task` each return at most 4,000 characters unless asked for more and say how many matches they left out. The skills stop telling agents to run `list` before every ask. · decision: D74
- R8 · A worker's brief gives each ruling as its question and what holds, and a brief already sent is not reported stale because the line format changed. · fact: handoffs/brief-lines.1.md: each issued brief records blockFormat 2 and a brief without it is compared in the old wording; seven tests cover it at 07df1ba
- R9 · A ledger changes format only through an explicit `migrate` command, which refuses while a card is claimed and leaves the printed text of every open card already shown byte-identical. · decision: D74
- R10 · A document or an active criterion that cites a superseded decision is reported with its file or criterion, its line and the replacement. A citation of a partly superseded decision is listed with the part named and does not fail the check. · decision: D74
- R11 · The lead cannot end a turn in which a ruling was recorded without giving that ruling a follow-up or a recorded reason that nothing follows. The recorder's existing `stop-check`, which the skill already requires before every stop, enforces it. · decision: D74
- R12 · The work adds no reading load: the words in every SKILL.md and reference file of `decision-needed` and `orchestrating-work` total no more than 10% above the 53,813 they hold on main today. · decision: D74
- R13 · Each pull request passes the repository's full verification, and agents following the changed orchestration skill do no worse on its trials than on main. · settled: The repository fixes the checks: npm run verify and the trial.py steps in distribution/agent-evaluation.md

## Conditional topics

- After D74: Upgrade path: an explicit migrate and new fields that older copies refuse, replacing D37 and the 27 December choice
- After D74: Repair after a merge once ids are taken by creating a file, replacing D11
