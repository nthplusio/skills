"""What the owner's kickoff answers let a run push, open and merge without a separate grant.

lifecycle.authorize decides grants and prohibitions. This module adds what a grant never needed: a target the kickoff
answers cannot reach, every spelling a prohibition may use, and the proof a merge of stacked work rests on."""

import re

import lifecycle
import run as recorder
import verification

ACTIONS = ("push", "open-pr", "merge")
NEEDS_GRANT = "that takes the owner's grant"


def counts(run):
    """Whether the kickoff answers count here. A run from before they did keeps its old rules until its plan holds
    an answer about merging."""
    return bool(run.meta.get("kickoffAuthority")) or "mergeStack" in (run.meta["authority"] or {})


def remotes(top):
    return (recorder.git(top, "remote") or "").split() if top else []


def bare(target, known):
    """A branch without the remote or ref prefix it was named with."""
    name = re.sub(r"^refs/(heads|remotes)/", "", target or "")
    first, _, rest = name.partition("/")
    return rest if rest and first in {"origin", *known} else name


def remote_of(target, known):
    """The remote a target names, else origin, else the only one."""
    first = re.sub(r"^refs/remotes/", "", target or "").partition("/")[0]
    return first if first in known else "origin" if "origin" in known else known[0] if len(known) == 1 else None


def spellings(target, known):
    name = bare(target, known)
    return dict.fromkeys([target, name, f"refs/heads/{name}", *(f"{r}/{name}" for r in ("origin", *known))]) if name else {}


def heads(top, remote, *names):
    """({branch: commit} on the remote, its default branch, that branch's commit), read now, or None. A remote that
    shows no HEAD has no default branch yet; one that hides which branch HEAD is gives False."""
    found = recorder.git(top, "ls-remote", "--symref", remote, "HEAD", *(f"refs/heads/{n}" for n in names))
    if found is None:
        return None
    default, refs = None, {}
    for value, ref in (line.split("\t") for line in found.splitlines()):
        if value.startswith("ref: "):
            default = value[len("ref: refs/heads/"):]
        else:
            refs[ref] = value
    head = refs.pop("HEAD", None)
    return {ref[len("refs/heads/"):]: value for ref, value in refs.items()}, default or (False if head else None), head


def reserved(run, name, known, default):
    """Why only the owner lets work into this branch, or None."""
    guarded = [(default, "the repository's default branch"), (run.plan.get("baseBranch"), "the plan's base branch"),
               (run.plan.get("prBase"), "the branch the final pull request targets")]
    return next((f"{name} is {what}; {NEEDS_GRANT}" for branch, what in guarded if branch
                 and (name == bare(branch, known) or name.endswith(f"/{bare(branch, known)}"))), None)


def push_fault(run, top, target, known):
    """Why the kickoff answer does not cover this push, or None. Pushing to a branch the owner merges into is a merge."""
    if re.search(r"^\+|[\s:*?\[\\^~]|^refs/(?!heads/|remotes/)|(^|/)HEAD$", target):
        return f"name the one branch to push as --target; for anything but a branch, {NEEDS_GRANT}"
    remote, name = remote_of(target, known), bare(target, known)
    _, default, _ = (heads(top, remote) if remote else None) or ({}, None, None)
    # Where no remote says which branch is its default, the usual names stand in for it.
    return reserved(run, name, known, default or (name if name in ("main", "master") else None))


def checked(run, row, tip, top):
    """Whether a verifier that did none of the task's work passed its latest attempt, at a commit that holds tip."""
    if not run.passed(row):
        return False
    workers = {entry["agentId"] for entry in row["history"]}
    for check in run.rows.values():
        if (check["type"] != "verifier" or check["status"] != "handed-off" or check["resultStatus"] != "success"
                or check["name"] not in run.tasks or row["name"] not in verification.covers(run, check["name"])
                or row["name"] in run.stale(check) or check["agentId"] in workers or run.wrong_commit(check)
                or check["history"][-1].get("reservation", {}).get("staleBrief")):
            continue
        try:
            named = recorder.read_handoff((run.workspace / check["handoffPath"]).read_text(encoding="utf-8"), True)["checked"]
        except (OSError, TypeError, UnicodeError):
            continue
        if not (named and tip) or inside(top, tip, recorder.commit_of(top, named)):
            return True
    return False


def inside(top, commit, head):
    return bool(commit and head) and recorder.git(top, "merge-base", "--is-ancestor", commit, head) is not None


def merge_fault(run, data, top, target, known, merge):
    """Why the lead may not merge this branch on the kickoff answer, or None. merge holds source, commit and ci."""
    if not top:
        return f"this run's root is not a Git repository, so nothing shows what the branch holds; {NEEDS_GRANT}"
    remote = remote_of(target, known)
    into, source, head = bare(target, known), bare(merge.get("source"), known), merge.get("commit")
    if why := reserved(run, into, known, None):
        return why
    if not source or not head or source == into:
        return "name the branch to merge with --source and its full head commit with --commit"
    if not (merge.get("ci") or "").strip():
        return f"give the CI result that shows {head[:12]} passed with --ci-passed"
    seen = heads(top, remote, into, source) if remote else None
    if seen is None or seen[1] is False:
        return "the remote does not say which branches it holds and which is its default; check it, or ask for the owner's grant"
    refs, default, trunk = seen
    if why := reserved(run, into, known, default):
        return why
    pushed = {bare(op["target"], known) for op in data["operations"] if op["action"] == "push" and op["status"] == "done"}
    pushed |= {bare(row["branch"], known) for row in run.rows.values() if row["whereabouts"] == "branch"}
    if into not in pushed or into not in refs:
        return f"{into} is not a branch this run pushed; {NEEDS_GRANT}"
    if refs.get(source) != head:
        return f"{source} is not at {head[:12]} on {remote}; pass its head there, with the CI result for that commit"
    if recorder.commit_of(top, head) != head or not recorder.commit_of(top, refs[into]):
        return f"fetch {source} and {into} from {remote} first"
    if (recorder.git(top, "rev-parse", "--is-shallow-repository") or "").strip() != "false":
        return "this checkout lacks the full history; run git fetch --unshallow first"
    owned = []
    for name, row in run.rows.items():
        task, landed = run.tasks.get(name), row["integration"] or {}
        tip = recorder.commit_of(top, landed.get("tip") or row["headCommit"])
        merged = recorder.commit_of(top, landed["commit"]) if landed.get("mode") == "merged" else None
        named = bool(row["attempts"]) and bare(row["branch"], known) == source
        if row["type"] == "verifier" or not (named or inside(top, tip, head) or inside(top, merged, head)):
            continue
        if task and not recorder.changes_files(task) and not named:
            continue  # It read this commit and changed nothing.
        if not run.integrated(row):
            return f"{source} holds the work of {name}, which is not recorded as integrated"
        if not checked(run, row, tip, top):
            return f"{source} holds the work of {name}, which has no passed independent check of that work on record"
        owned += [commit for commit in (tip, merged) if commit]
    if not owned:
        return f"{source} holds no commit this run recorded for a task; {NEEDS_GRANT}"
    base = next((c for c in (recorder.commit_of(top, ref) for ref in (f"{remote}/{bare(run.plan.get('baseBranch'), known)}",
                                                                      run.plan.get("baseBranch"))) if c), None)
    known_work = [f"^{c}" for c in (refs[into], base, recorder.commit_of(top, trunk), *owned) if c]
    extra = recorder.git(top, "rev-list", "--no-merges", head, *known_work)
    if extra is None or extra.split():
        return (f"{source} holds commits no checked task recorded, such as {(extra or 'unknown')[:12]}; have them "
                "checked and integrated, or ask for the owner's grant")
    return None


def authorize(run, data, action, target, grants, merge=None):
    """lifecycle.authorize for the lead's own effects, with the kickoff answers. (allowed, why, grant ID)."""
    if action not in ACTIONS or not counts(run):
        return lifecycle.authorize(None, action, target, grants)
    top = recorder.top_of(run.meta["root"])
    known = remotes(top)
    denials = [g for g in grants if g["effect"] == "deny"]
    for name in {**spellings(target, known), **spellings((merge or {}).get("source"), known)}:
        allowed, why, grant = lifecycle.authorize(None, action, name, denials)
        if grant:
            return allowed, why, grant
    allowed, why, grant = lifecycle.authorize(None, action, target, grants, legacy=run.meta["authority"])
    if not allowed and action == "merge" and run.meta["authority"].get("mergeStack") is not True:
        why = f"plan.json authority.mergeStack is not true, and {why}"
    if allowed and not grant:
        fault = (merge_fault(run, data, top, target, known, merge or {}) if action == "merge" else
                 push_fault(run, top, target, known) if action == "push" else None)
        if fault:
            return False, fault, None
    return allowed, why, grant
