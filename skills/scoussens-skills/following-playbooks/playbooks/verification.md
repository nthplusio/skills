# Verification

Use when finished work needs an independent verdict before someone relies on it. To write the check for a bug you are fixing, use bug-fix. To compare two versions, use evaluation.

## Steps

1. **Pin the version.** Write down the exact commit or file you check, and what each acceptance check promises the user. Stop if the version you were given is not the one in front of you.
2. **Collect what is already proven.** Read the test results you were given. Rely on a result only when it names this version and the command that produced it. Look for the project's [list of proven checks](../references/project-checks.md) and pick those that cover this change.
3. **Prove the setup.** Run one case you know should pass. If the environment, data or script fails there, report the check as blocked, with no verdict on the work.
4. **Match the proof to the promise.**
   - A fixed bug: the original failure happens on the old version and not on this one.
   - The same behavior in new code: old and new give the same output for the same inputs, including odd ones.
   - A faster or smaller result: repeated measurements of both versions, with their spread.
   - A new feature: you used it the way its user would, from start to finish.
   - A written claim: you opened the source and it says so.
5. **Try to break it.** Spend most of your effort here. Try empty, repeated, interrupted, out-of-order and unauthorized use, and whatever sits next to the change. Where a known bad case exists, confirm that your check rejects it.
6. **Finish the round.** Keep going after the first failure, so one repair can cover them all. For each failure save the steps, the expected result and what happened, then run it on the starting version to see whether it is new.

On a recheck, cover the points that failed, what the fix touched and nearby cases of the same rule. Name what you left out as not checked.

## Done when

Every acceptance check has a verdict backed by something you ran on the pinned version, or is listed as not checked with the reason.

## Report

The verdict, the version, each acceptance check with its evidence, failures with steps to repeat them, what you tried that held, results you relied on without rerunning, and what you did not check.
