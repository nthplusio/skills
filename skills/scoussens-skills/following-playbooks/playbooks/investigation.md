# Investigation

Use when the result is an answer, diagnosis or recommendation and nothing should change. If the owner also wants the fix, continue with bug-fix or performance once the cause is known.

## Steps

1. **State the question.** Write what answer would settle it and what decision depends on it. Check that the reported behavior really happens.
2. **Go to the direct source.** Prefer the running system, the original record or the code itself over descriptions of it. Note the version and time of what you examined.
3. **Capture before reducing.** Save the raw evidence first, such as a trace, log, profile, query result or document. An existing capture is fixed evidence, so work from a copy.
4. **Reduce it.** Put large captures in a form you can query, then narrow to the few facts that carry the answer.
5. **Try to prove yourself wrong.** Name the strongest other explanation and look for evidence that separates the two. For a cause, predict an observation and check it where that is safe.
6. **Trace it to its place.** Point to the exact file and line, record or passage. If the evidence cannot reach that far, say where it stops.

Temporary logging or scratch scripts are fine outside the subject. Ask before instrumenting a live or shared system.

## Done when

The question from step 1 has an answer whose main claims each cite evidence, and each claim is marked as observed, inferred or unknown.

## Report

The answer first, then the evidence, the strongest alternative and why it lost, what remains unknown, and where the captures are.
