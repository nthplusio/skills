# Refactor

Use when structure should improve and behavior should stay the same. If behavior should change, use feature or bug-fix.

## Steps

1. **Pin the behavior.** Find what callers rely on, including errors, ordering, output format and side effects. Capture it with existing tests, a characterization test or saved outputs from realistic inputs. Show the pin catches a deliberate break. A type check is not a pin.
2. **Name the target.** State which branch, duplicate, layer or invalid state will disappear. If nothing disappears, stop and report that the change is not worth making.
3. **Subtract first.** Delete dead code and needless layers before introducing the new shape.
4. **Move in small steps.** Keep the pin passing after each one. Move every caller and remove the old path in the same change. Keep the old path only when callers outside your reach depend on it, and name them.
5. **Search for leftovers.** Look for old names in strings, configuration, documentation and generated files as well as code.
6. **Compare old and new.** Run both versions on the same realistic inputs and compare the results. Explain every difference or remove it.

Bugs you find stay as they are. Report them, so this change remains one that alters nothing.

## Done when

The unchanged pin passes, old and new results match on realistic inputs, and the thing named in step 2 is gone.

## Report

What structure changed, what became simpler, how you pinned the behavior, the comparison result, and any bugs found and left alone.
