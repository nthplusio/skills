# Recover a branch write

After an interruption, timeout, or delayed PR head, repeat the original `branch_write.py` command with **`--resume` instead of `--write`**. Keep the original action, reviewed SHA, repository, PR, remote, and orchestration workspace. Resume reads the destination and records receipts; it never pushes or sends a PUT. Without either flag the command is a dry run.

For an orchestrated `push-fix`, the owner supplies `--run-py <path-to-run.py> --workspace <absolute-run-directory> --writer <current-writer>` from the first invocation. The helper uses the existing run’s `effect --intend push --target <remote>/<branch> --commit <SHA>`, checks permission immediately before pushing, and settles that operation from observed evidence. A duplicate intent permits inspection only. Leave uncertain effects open. Do not run a separate push or switch to standalone mode.

- **Push confirmed by Git, PR delayed:** `git ls-remote` shows the pinned commit. The helper records the push once. Wait for the PR API to agree before reviewing the new head. A changed local `HEAD` is not evidence about the remote.
- **Update accepted:** GitHub accepted the request, not necessarily the merge. Resume when the head moves. To recover a lost response, Git and the PR must agree on a merge whose parents are the reviewed head and the saved base, in that order.
- **Rejected:** the destination explicitly refused the write. Review the reason and current head before considering a new authorized attempt.
- **Race:** inspect the competing tip and review again. A different commit is not evidence that this write succeeded.
- **Unknown:** keep the operation pending. An unchanged tip or unavailable read does not prove failure. Resume after fresh evidence is available. If the observations remain inconclusive, report the hold to the owner rather than retrying.

`ledger.state_dir(repo)` holds `pending-branch-<PR>.json` until reconciliation, its `.lock` for serialization, and `writes.jsonl` for confirmed writes. The pending file binds an orchestrated push to its run operation ID; only the run owns the effect receipt. Do not remove pending state to bypass a hold.
