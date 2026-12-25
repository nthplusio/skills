# A project's list of proven checks

A project that has its own verification skill, such as `verify-<app>`, or a verification document keeps one list of the checks known to work there. It lets a checker pick the few that cover a change. Keep it in that project beside its scripts, never in this skill.

Use one entry per check:

```markdown
### <name>

- Proves: <the promise to the user>
- Affected by: <paths, screens or rules whose change makes this check worth running>
- Run: `<exact command, or the steps>`
- Needs: <accounts, data, services, device>
- Takes: <minutes>
- Proven: passed on <good commit>, failed on <bad commit or planted fault>, <date>
- Caught: <failures it has found, or none yet>
```

- **Proven means both runs happened.** A check that has only ever passed may be unable to fail. Until it has failed on a known bad version, write `Proven: no` and do not rely on its pass.
- **Proof lapses** when the script, the screen it drives or the rule it checks changes. Run both versions again and update the entry.
- **Pick by "Affected by".** Skip a check that nothing in the change can affect, and say you skipped it.
- **Remove a check** that another one covers.

Add or update an entry only when the project's files are yours to change. Otherwise put the proposed entry in your report.
