# Feature

Use when someone should be able to do something new. If the design is still open and trying it would settle it, use prototype first.

## Steps

1. **Write the use.** Describe who does what and what they see, as steps you can perform at the end. Include one failure or empty case.
2. **Find its home.** Locate the code that already owns this behavior and an existing feature built the same way. Follow that pattern, or say why it does not fit.
3. **Settle the data first.** Name what is stored or passed, who writes it, which states are valid and what happens to existing data. Choose a shape in which invalid states cannot be written.
4. **Build a thin path.** Make the smallest version that works from end to end, then perform the main steps from step 1.
5. **Fill it in.** Add the remaining cases one at a time and check each before the next. Leave out options nobody asked for.
6. **Protect the promise.** Add tests for behavior users or callers rely on, through the interface they use. Check one with a plausible wrong implementation to show it can fail.
7. **Use it.** Perform every step from step 1 in the running product, including the failure case. Then check the neighboring features that share its code or data.

## Done when

Every step written in step 1 works in the running product, existing data still works, and the tests fail when the promise is broken.

## Report

What someone can now do, the design choices the owner may want to change, evidence from using it, and what you left out.
