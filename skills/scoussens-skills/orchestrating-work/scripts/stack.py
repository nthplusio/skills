"""What the owner's kickoff answers let a run push and open pull requests without a separate grant.

lifecycle.authorize decides grants and prohibitions. This module adds what a grant never needed: a target the kickoff
answers cannot reach, and every spelling a prohibition may use."""

import re

import lifecycle
import run as recorder

ACTIONS = ("push", "open-pr")
NEEDS_GRANT = "that takes the owner's grant"


def counts(run):
    """Whether the kickoff answers count here. A run from before they did keeps its old rules."""
    return bool(run.meta.get("kickoffAuthority"))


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
    if re.search(r"^\+|[\s:*?\[\\^~]|^refs/(?!heads/|remotes/)", target):
        return f"name the one branch to push as --target; for anything but a branch, {NEEDS_GRANT}"
    remote, name = remote_of(target, known), bare(target, known)
    _, default, _ = (heads(top, remote) if remote else None) or ({}, None, None)
    # Where no remote says which branch is its default, the usual names stand in for it.
    return reserved(run, name, known, default or (name if name in ("main", "master") else None))


def authorize(run, action, target, grants):
    """lifecycle.authorize for the lead's own effects, with the kickoff answers. (allowed, why, grant ID)."""
    if action not in ACTIONS or not counts(run):
        return lifecycle.authorize(None, action, target, grants)
    top = recorder.top_of(run.meta["root"])
    known = remotes(top)
    denials = [g for g in grants if g["effect"] == "deny"]
    for name in spellings(target, known):
        allowed, why, grant = lifecycle.authorize(None, action, name, denials)
        if grant:
            return allowed, why, grant
    allowed, why, grant = lifecycle.authorize(None, action, target, grants, legacy=run.meta["authority"])
    if allowed and not grant and action == "push" and (fault := push_fault(run, top, target, known)):
        return False, fault, None
    return allowed, why, grant
