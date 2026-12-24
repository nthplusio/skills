# Evaluation

Use when you need to know whether one version of something is better than another and results vary, such as a prompt, model, skill or ranking rule. To improve one stable number, use performance.

## Steps

1. **Name the decision.** Write what you will do if the new version wins, loses or ties. Choose what counts as better, including what must not get worse.
2. **Fix the rules before running.** Write down the cases, the checks, the number of runs, what excludes a run and the result needed to switch. Changing them after seeing results starts a new evaluation.
3. **Choose fair cases.** Take them from real use, with some hard ones and some the change should leave alone. Keep out any case used to build either version, and search both for memorized answers.
4. **Keep a comparison.** Run the current version on the same cases, under the same conditions. Try a few first. If both versions pass or fail everything, the cases cannot tell them apart.
5. **Hide the test.** Whatever is being evaluated sees an ordinary request. Leave out the checks, the other version and words such as test, score or compare, in file names too. Give each run a fresh copy.
6. **Prove the checks.** Feed each one a known good and a known bad result. It must accept one and reject the other.
7. **Run and repeat.** Repeat enough to see how much results vary on their own. Count every run, including failed ones. Get approval before spending money or contacting real people.
8. **Judge blind.** Use fixed checks wherever they can decide. For the rest, have someone who made neither version score them unlabeled, in mixed order.
9. **Read the outputs yourself.** Confirm that each run really used its version, and look for wins the checks gave for the wrong reason.

A difference smaller than the usual variation is a tie.

## Done when

The rules from step 2 give an answer from every planned run, or you report that the evaluation cannot tell.

## Report

The recommendation, results for both versions with their spread, cases that got worse, excluded runs with reasons, and what the cases do not cover.
