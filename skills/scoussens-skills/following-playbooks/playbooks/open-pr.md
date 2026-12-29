# Open a PR

Use when finished work should become a pull request someone can review quickly. If one is already open and needs work, use pr-to-green.

## Steps

1. **Check what would be included.** Compare the branch with its base and read the whole difference, including uncommitted files. Leave unrelated edits, debug output and private data out. Preserve other people's changes where they are.
2. **Find the house rules.** Look for a pull request template, a contributing guide and the titles of recent merged ones. Where they differ from this playbook, follow them.
3. **Shape the commits.** Make each one a single idea that works on its own, in the order a reviewer should read them. Reorder only commits that nobody else has. Split work that could land separately.
4. **Run the checks.** Use the commands the repository names, on the exact commit you will push.
5. **Write the title.** Name what changes for the reader. Without a house style, use `type(scope): subject`.
6. **Write the body.** Fill in every section of the template. Without one, use Why, What changed, How it was verified, and Not verified. Keep it under 40 lines. Give the reason first, then what the difference cannot show: a choice you rejected, what else it could affect, and the decisive output of a check. Claim only what you ran.
7. **Open it with permission.** Pushing and opening need the owner's authority. Without it, hand over the branch with the title and body. After opening, read the pull request back and confirm its base, commits and files.

## Done when

A reviewer can tell from the body why the change exists and how it was checked. The pull request, or the prepared branch, holds only the intended work, and the house rules are met.

## Report

The link, or where the draft is, then the base and head commit, what you left out, the checks you ran and what is unverified.
