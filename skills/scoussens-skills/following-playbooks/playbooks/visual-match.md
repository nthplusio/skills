# Visual match

Use when the result must look the same as an existing screen, component or approved design. If the look is open to choice, use prototype.

## Steps

1. **Capture the baseline.** Before any change, record every state in scope: default, hover, focus, empty, error and long content, at each width and theme. Save the exact settings that produced each capture.
2. **Prove the comparison.** Compare the baseline with a second capture of itself. It must match. Then shift something by one pixel and confirm the comparison notices. Freeze sources of change such as animation, dates and loading fonts.
3. **Do shared parts first.** Match tokens and shared components before the screens that use them.
4. **Match one component at a time.** Compare each state with its baseline and explain every difference by its cause, such as spacing, font or color.
5. **Fix the implementation.** The baseline, tolerance and comparison stay as they were. If the baseline looks wrong, show the owner and wait for a ruling on that component while you continue with others.
6. **Check it still works.** Use the component with pointer and keyboard. A matching picture can hide a broken control.

When the source is a design file, exact pixels may differ because fonts render differently. Agree a tolerance before comparing and report it.

## Done when

Every state in scope matches its untouched baseline within the agreed tolerance, which is zero unless the owner set one, and its interactions still work.

## Report

Each component and state with its difference, before and after captures, the settings and tolerance used, and anything that does not match yet.
