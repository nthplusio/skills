# Performance

Use when a number should improve, such as time, memory, size or cost. If the output is wrong as well as slow, use bug-fix first.

## Steps

1. **Fix the goal.** Name one metric, which direction is better, the target and when to stop. Pick a workload that shows the reported complaint. If none does, find one before changing anything.
2. **Build the measurement.** Use one repeatable command that prints the metric, the amount of work done and any errors. Run it on an easy case and a hard case to show it can tell them apart.
3. **Record the baseline.** Repeat runs until you know the noise. Save the median, the spread and a passing run of the existing tests. From here the measurement stays fixed. If it proves wrong, repair it and take the baseline again.
4. **Find the limit.** Profile or trace to learn where the time or space goes. State the largest gain each idea could give.
5. **Try one idea at a time.** Take them in this order: skip the work, reuse its result, do less of it, delay it, run it in parallel, make it cheaper.
6. **Keep or revert.** Measure before and after. Keep a change only when it beats the noise and the tests pass. Otherwise revert all of it. Log each attempt with its hypothesis, both numbers and the verdict.
7. **Change direction when stalled.** After three rejected ideas in a row, profile again and try a different kind of idea.
8. **Measure the final result.** Compare it with the original baseline on the same machine and workload. Check that no cost moved somewhere else, such as memory or startup.

## Done when

The target is met beyond the noise with tests passing, or the remaining ideas are listed with why they are not worth their cost. The target stays as agreed.

## Report

The workload, baseline and final numbers with spread, what you kept, what you reverted, the attempt log, and any cost that rose.
