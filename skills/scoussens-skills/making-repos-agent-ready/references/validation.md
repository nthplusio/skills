# Validation

Validation is the fast, deterministic check an agent runs after every change. The biggest single gain for agent work is a check the agent runs itself that returns pass or fail.

## One verify command

Name one command that runs format check, lint, typecheck and unit tests, and exits non-zero on any failure. Reuse the repository's native task runner: an npm script (`verify` or `check`), a Make or just target, a `tox` environment, or a `scripts/verify` file. Compose existing scripts rather than duplicating their bodies:

```json
"verify": "npm run format:check && npm run lint && npm run typecheck && npm test"
```

When a repository already has several `check:*` scripts, the verify command runs the fast, deterministic ones. Slow, networked or account-bound checks stay separate and are named in the instruction file with when to run them.

Measure the verify command on a warm checkout and record the time. Run times vary between runs on the same code, so when a run is near the five-minute line or the two runs you have differ by more than about a fifth, record both times and judge `validation.fast` on the slower one. Over about five minutes, plan a split: the pre-commit hook runs the changed-file subset, and the full command stays the CI gate. For a deeper CI redesign, hand off to `optimize-ci` when it is installed.

## Single test

Document how to run one test file and one test by name, such as `npx vitest run src/cart.test.ts -t "applies discount"` or `pytest tests/test_cart.py::test_discount`. Agents waste time running the whole suite to check one change.

## Pre-commit hook

Run fast checks on staged files first, then the quick whole-project checks: formatter and linter on staged files, then typecheck. Leave slow suites to the verify command and CI. Use the repository's ecosystem: `husky` with `lint-staged` for JavaScript, the `pre-commit` framework or `lefthook` for Python and mixed repositories, a tracked `.githooks/` directory with `core.hooksPath` set by the setup command otherwise. Make the setup command install the hook, so a fresh clone gets it.

## Actionable errors

A failure should name the file and line, and a custom check should name the fix. Prefer the linter's `--format` options that print one line per problem. When a single failure prints thousands of lines, cap or filter the output in the script, keeping the first failure intact.

## CI parity

CI runs the same verify command. When CI runs checks the verify command lacks, add them to the command or document why they differ.
