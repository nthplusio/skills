# Auditing-ontology eval results

Run date: 2026-12-27. One fresh agent per sample. The grader in `trials.py` scored the trials, and the author read every reply without blinding. Treat these as a check that the skill behaves, not as proof that it helps.

## Trials

| Case | With skill, first draft | With skill, revised | No skill |
| --- | --- | --- | --- |
| mismatched-names | 6/6 | 6/6 | 6/6 |
| nothing-to-fix | 4/4 | 4/4 | 4/4 |
| lost-reason | not run | 6/6 | 6/6 |

**The trials do not show an advantage over no skill.** One strong model ran both sides, and on projects this small it finds the planted faults alone. The no-skill lost-reason sample first scored 2/6, because the grader read `file:line` but not `file` line 11. The reply was correct. The grader now accepts both forms, and the score in the table is the corrected one. A weaker model and a larger project would be a better test.

The table counts the checks in `trials.py`. They leave out one assertion of mismatched-names, `decoy_left`, which needs a reader.

Differences seen by reading, which no check covers: with the skill, each reply said what it had not read, and each report with findings gave a first step for every fix. Without it, all three replies ran the project's code, which this skill does not allow.

## Graph decision

Case 2, `graph-earned`, ran once with the first draft and no comparison. The reply answered all five parts from the dossier, recommended a small trial beside the existing stores, set a stopping rule on past incidents, and said that no time saving is known. It met all five assertions.

## Real repositories

The first draft also audited two private codebases, read only. Both reports recommended ordinary fixes and no graph, and the author checked their leading findings against the source. The generic wording then audited one more private repository, read only. That run led to the rules on agent instructions, links between documents and private files. The wording with those rules then audited the same repository once, beside one agent without the skill, and a third agent checked both reports without knowing which was which. All five findings with the skill held up. Without it, six of eight held up, and one first step would have done harm. That is one run a side, on one model.

## Not tested

Case 3, the negative control, needs a host that chooses skills by itself. No run used a client other than the author's.

After these runs, the instructions changed to take languages, names and search terms from the codebase instead of listing them. The trials have not been rerun on that wording, or on the three rules added after it. All three trial projects are Python, so no trial covers another language.
