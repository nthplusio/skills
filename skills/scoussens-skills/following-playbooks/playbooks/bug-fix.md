# Bug fix

Use when existing behavior is wrong and should be corrected. If only a diagnosis is wanted, use investigation.

## Steps

1. **Reproduce it.** Trigger the failure where the user meets it and save the exact input and output. If it will not fire, tighten the conditions or add logging until it does. Ask the reporter only after naming what you cannot reach.
2. **List the possible causes.** Trace the path from input to symptom and check the history of the code involved. Write down each cause that would explain everything observed, including why the working cases work.
3. **Eliminate them.** Run the check that rules out the most causes, then repeat until one remains. Prove that one by predicting a result you have not yet seen, then observing it.
4. **Find the first wrong step.** Fix where the state first goes wrong. A guard at the symptom is a fix only when the guarded state is legitimate.
5. **Look for siblings.** Name the rule the bug broke, then try other inputs, orders and callers that could break the same rule. Record which ones fail.
6. **Make the check fail first.** Turn the reproduction into an automated test when a cheap one is possible, and watch it fail for the right reason. Otherwise keep the manual reproduction as the check.
7. **Fix it.** Make the smallest change the evidence supports. Undo edits made for causes you ruled out.
8. **Run the same reproduction.** It must pass, along with the siblings from step 5 and the existing tests. A passing unit test does not replace the reproduction.

If two fixes built on the same assumption fail, stop fixing. Write the assumption down and test it directly.

## Done when

The original reproduction failed before the change and passes after it, the cause is proven, and each sibling case passes or is reported.

## Report

What was broken, the cause and its proof, the fix, the reproduction's output before and after, and the siblings you tried.
