"""What the owner's kickoff answers let a run push, open and merge without a separate grant.

lifecycle.authorize decides grants and prohibitions. This module adds what a grant never needed: a target the kickoff
answers cannot reach, every spelling a prohibition may use, and the proof a merge of stacked work rests on."""

import json
import re
from pathlib import Path

import directives
import intake
import kickoff
import lifecycle
import quality
import repo_plan
import run as recorder
import verification
from persistence import Refusal

FLAGS = {"push": "pushBranches", "open-pr": "openPullRequest", "merge": "mergeStack"}
NEEDS_GRANT = "that takes the owner's grant"
ONE_BRANCH = f"name the one branch of this run to push as --target; for anything else, {NEEDS_GRANT}"
UNREAD = ("the remote does not say which branch is its default; check that it can be read, name it as <remote>/<branch> "
          "when there are several, or ask for the owner's grant")
ON_A_CARD = ("Put the S4 options that kickoff.py questions prints on a decision card word for word, record the owner's answer "
             "with reply-card or link-ruling --purpose design, then sync; or record a typed line with grant")
ASK_AGAIN = f"plan.json allows more than the owner's kickoff answer, which an edit cannot widen. {ON_A_CARD}"
CI = '{"commit": "<full head SHA>", "source": "<link>", "checks": {"<name>": "passed"}}'


def answers(run, live=True, lapsed=()):
    """What the owner's answer to S4 allows, as {flag: true}: the newest one linked from a decision card, else the one init
    recorded. None in a run from before kickoff answers counted. A newest answer that cannot be verified allows nothing.
    Without live, the answer counts as the run recorded it: a lead below cannot read the owner's messages again.
    What init took from a run above does not count for the flags in lapsed; a linked answer does."""
    texts, linked = dict(kickoff.PUBLISH), []
    for key in getattr(run, "goal", {}).get("rulings", {}):
        entry = quality.entry(run.ledger, key)
        if entry and any(intake.option_text(option) in texts for option in entry["options"]):
            linked.append((intake.moment(run.goal["rulings"][key]["observation"]["at"]), key))
    if not linked:
        first = run.meta.get("kickoffAuthority")
        return first and {flag: allowed for flag, allowed in first.items() if flag not in lapsed}
    try:
        newest = max(linked)[1]
        link = run.goal["rulings"][newest]
        proof = directives.authority(run, newest, "design") if live else link["observation"]
        if link["ruling"] != quality.fingerprint(run.ledger, newest) or intake.on_leads_word(run, proof):
            return {}
        return texts.get(intake.option_text(intake.picked(run, proof)), {})
    except Refusal:
        return {}


def read_above(workspace):
    """(the run in this workspace, why it cannot be read), one of them None."""
    try:
        return recorder.Run(workspace), None
    except (recorder.Refusal, Refusal, OSError, ValueError, KeyError, TypeError) as err:
        return None, f"cannot be read: {err}"


def slices(above, handle, names=None):
    """The tasks, of those named, that the run above now shows as dispatched to this handle."""
    return [name for name, row in above.rows.items() if row["agentId"] == handle and row["handleTerm"] != "lead"
            and (names is None or name in names)]


def holds(above, lapsed):
    """The permissions a run above has on record now. Its grants are not handed down, so an older run holds none."""
    allowed = answers(above, False, lapsed) or {}
    return {flag: True for flag in FLAGS.values() if allowed.get(flag) and above.meta["authority"].get(flag)}


def handed_down(workspace, handle):
    """(what a second-level run led by handle may hold, why no more, what init records of the run above)."""
    if not workspace:
        return {}, "Name the run above with --parent-run", {}
    above, fault = read_above(workspace)
    if fault:
        return {}, f"The record of --parent-run {workspace} {fault}", {}
    tasks = slices(above, handle)
    link = {"above": str(Path(workspace).resolve()), "aboveTasks": tasks}
    if not tasks:
        return {}, f"The record of --parent-run {workspace} shows no task dispatched to {handle}", link
    stop, lapsed = standing(above)
    if stop:
        return {}, f"The owner cancelled the goal of --parent-run {workspace}", link
    return holds(above, lapsed), f"The run above, {workspace}, holds no more", link


def standing(run):
    """(why the owner's cancel of this goal, or of the goal of a run above, stops every push, pull request and merge, or None;
    {flag: why what this run took from the run above no longer counts}). A run above that can no longer be read may be
    cancelled, so it stops them too."""
    if getattr(run, "goal", {}).get("status") == "cancelled":
        return "the owner cancelled this goal, so nothing is pushed, opened or merged for it", {}
    if not (workspace := run.meta.get("above")):
        return None, {}
    above, fault = read_above(workspace)
    if fault:
        return f"the record of the run above, {workspace}, {fault}. Restore it first, since its goal may be cancelled", {}
    stop, lapsed = standing(above)
    if stop:
        return f"the owner cancelled the goal of the run above, {workspace}, so nothing is pushed, opened or merged below it", {}
    mine = slices(above, run.meta["writer"], run.meta.get("aboveTasks"))
    held = holds(above, lapsed) if mine else {}
    why = "no longer holds {}" if mine else f"no longer shows this run's task as dispatched to its lead, {run.meta['writer']}"
    return None, {f: f"the run above, {workspace}, {why.replace('{}', f)}" for f in FLAGS.values() if f not in held}


def within(run, wanted, lapsed=()):
    """(the plan's authority without what the owner's answers do not allow, the flags left out). In a run from before they
    counted, the other two still tell workers what they may do; the lead needs a grant for each."""
    allowed = answers(run, lapsed=lapsed)
    if allowed is None:
        allowed = {**wanted, "mergeStack": False}
    wider = [flag for flag in FLAGS.values() if wanted.get(flag) and not allowed.get(flag)]
    return {**wanted, **dict.fromkeys(wider, False)}, wider


def left_out(wider):
    return f"authority: {', '.join(wider)} not taken. {ASK_AGAIN}"


def goal_answers(runs):
    """What the runs of a goal recorded of the owner's kickoff answers, or None when none did. Each later run holds at most
    what the first did, so together they are the first's."""
    found = [recorder.read_json(ws / "state.json", "state.json")["run"].get("kickoffAuthority") for ws in runs
             if (ws / "state.json").exists()]
    found = [answer for answer in found if answer is not None]
    return {flag: True for answer in found for flag, allowed in answer.items() if allowed} if found else None


def remotes(top):
    return (recorder.git(top, "remote") or "").split() if top else []


def bare(target, known):
    """A branch without the remote or ref prefix it was named with."""
    name = re.sub(r"^refs/(heads/|remotes/[^/]+/)", "", target or "")
    first, _, rest = name.partition("/")
    return rest if rest and first in {"origin", *known} else name


def remote_of(target, known):
    """The remote a target names, else origin, else the only one."""
    first = re.sub(r"^refs/remotes/", "", target or "").partition("/")[0]
    return first if first in known else "origin" if "origin" in known else known[0] if len(known) == 1 else None


def hits(grant, action, target, known):
    """Whether a prohibition or revoked grant speaks of this branch, in any spelling. An unknown first part of the
    owner's target may be a remote this checkout lacks, so the rest counts too."""
    known = {*known, "upstream"}
    named = {grant["target"], bare(grant["target"], known)}
    named |= {rest for name in named if (rest := name.partition("/")[2]) and not rest.startswith("*")}
    return lifecycle.covers(grant["action"], action) and any(
        lifecycle.covers(pattern.casefold(), name.casefold()) for pattern in named for name in (target, bare(target, known)))


def heads(top, remote, *tags):
    """({branch: commit} on the remote, its default branch or None when it does not say, which of these tags it has), read
    now, or None when it cannot be read."""
    found = recorder.git(top, "ls-remote", "--symref", remote, "HEAD", "refs/heads/*", *(f"refs/tags/{t}" for t in tags)) \
        if remote else None
    default, refs = None, {}
    for value, ref in (line.split("\t") for line in (found or "").splitlines()):
        if ref == "HEAD" and value.startswith("ref: refs/heads/"):
            default = value[len("ref: refs/heads/"):]
        elif not value.startswith("ref: "):
            refs[ref] = value
    branches = {ref[len("refs/heads/"):]: value for ref, value in refs.items() if ref.startswith("refs/heads/")}
    return None if found is None else (branches, default, [t for t in tags if f"refs/tags/{t}" in refs])


def copies(top, remote):
    """What heads reads, as this checkout last saw it. Needs no network."""
    prefix, default, refs = f"refs/remotes/{remote}/", None, {}
    found = recorder.git(top, "for-each-ref", "--format=%(refname) %(objectname) %(symref)", prefix) if remote else None
    for ref, commit, symref in (line.split(" ") for line in (found or "").splitlines()):
        if ref == f"{prefix}HEAD":
            default = symref[len(prefix):] or None
        else:
            refs[ref[len(prefix):]] = commit
    return refs, default


def reserved(run, name, known, default):
    """Why only the owner lets work into this branch, or None. Some hosts and disks ignore case in a name."""
    guarded = [(default, "the repository's default branch"), (run.plan.get("baseBranch"), "the plan's base branch"),
               (run.plan.get("prBase"), "the branch the final pull request targets")]
    return next((f"{name} is {what}; {NEEDS_GRANT}" for branch, what in guarded if branch
                 and f"/{name}".casefold().endswith(f"/{bare(branch, known)}".casefold())), None)


def ours(run, data, remote, known):
    """The branches this run pushed to the remote or its plan gives a task."""
    return ({bare(op["target"], known) for op in data["operations"] if op["action"] == "push" and op["status"] == "done"
             and remote_of(op["target"], known) == remote}, {bare(row["branch"], known) for row in run.rows.values()})


def guarded(run, refs, default, known):
    """What the remote's default, base and pull-request base branches hold."""
    return [refs[b] for b in (default, *(bare(run.plan.get(key), known) for key in ("baseBranch", "prBase"))) if b in refs]


def recorded(run, top, published=()):
    """What integrate recorded for this run's tasks, in any attempt, as (start, tip, commit). Work a pull request landed counts
    only where the remote's own branches hold it, since what lies under it is nobody's task."""
    found = [(entry["start"], entry["tip"], entry["commit"]) for row in run.rows.values() for entry in row.get("landed", [])]
    for row in (row for row in run.rows.values() if row["integration"]):
        commit = row["integration"]["commit"]
        if row["integration"]["mode"] != "merged" or any(inside(top, commit, head) for head in published):
            found.append((row["startCommit"], row["integration"]["tip"], commit))
    return found


def known_here(top, refs):
    return [c for c in (recorder.commit_of(top, ref) for ref in dict.fromkeys(refs)) if c]


def ends(top, work):
    return known_here(top, [c for _, tip, commit in work for c in (tip, commit)])


def own(top, work):
    """The commits that are this work: what each branch adds to its starting commit, or the whole branch with no start on
    record, and the commit integrate recorded."""
    return {c for start, tip, commit in work if tip
            for c in (commit, *(outside(top, tip, [start] if start else []) or []))}


def outside(top, commit, inside_of):
    """The commits that commit brings beyond those, newest first, or None when Git cannot say."""
    found = recorder.git(top, "rev-list", commit, *(f"^{c}" for c in inside_of))
    return None if found is None else found.split()


def plan_record_only(run, top, commit):
    """Whether a commit changes nothing but the run's own plan record files."""
    try:
        files = repo_plan.Records(run, run.limits and run.limits["decision"]).files
        prefix = Path(run.meta["root"]).resolve().relative_to(Path(top).resolve())
    except (OSError, ValueError):
        return False
    found = recorder.git(top, "diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", "-m", "--root", "-z", commit)
    return found is not None and {p for p in found.split("\0") if p} <= {(prefix / name).as_posix() for name in files}


def stray(run, top, commit, held, mine=()):
    """The newest commit that commit brings beyond those held, those in mine and the run's own plan record, or None.
    "unknown" when Git cannot say."""
    extra = outside(top, commit, held)
    return "unknown" if extra is None else next((c for c in extra if c not in mine and not plan_record_only(run, top, c)), None)


def integrate_fault(run, data, top, task, commit, tip):
    """Why integrate may not record this commit for a task, or None. It takes the local copy of the remote and the commit init
    found as what is already there, so it needs no network. push_fault proves what a push brings against the remote."""
    known = remotes(top)
    remote = remote_of(None, known)
    refs, default = copies(top, remote)
    published = guarded(run, refs, default, known)
    there = [*published, *(refs[b] for b in ours(run, data, remote, known)[0] if b in refs), (run.meta["baseline"] or {}).get("head")]
    extra = stray(run, top, commit, ends(top, recorded(run, top, published)) + known_here(top, there),
                  own(top, [(run.row(task)["startCommit"], tip, commit)]))
    return extra and (f"commit {commit[:12]} also brings {extra[:12]}, which is neither work {task} added after its starting "
                      "commit nor recorded work. Record it by name with integrate --commit as a task's work first, bring a "
                      "checked branch in with --intend merge, or ask for the owner's grant. If the remote already holds it, "
                      "fetch first")


def push_fault(run, data, top, target, known, commit):
    """Why the kickoff answer does not cover this push, or None. Pushing to a branch the owner merges into is a merge."""
    remote, name = remote_of(target, known), bare(target, known)
    if (re.match(r"[-+]|@$|(head$|(refs|heads|tags|remotes)/)", name, re.I)
            or target not in (name, f"refs/heads/{name}", f"{remote}/{name}", f"refs/remotes/{remote}/{name}")
            or not top or recorder.git(top, "check-ref-format", f"refs/heads/{name}") is None):
        return ONE_BRANCH if top else f"this run's root is not a Git repository, so nothing shows what a push brings; {NEEDS_GRANT}"
    if not (seen := heads(top, remote, name)) or not seen[1]:
        return UNREAD
    refs, default, tags = seen
    if why := reserved(run, name, known, default):
        return why
    pushed, planned = ours(run, data, remote, known)
    there = [branch for branch in refs if branch.casefold() == name.casefold()]
    if tags or recorder.commit_of(top, f"refs/tags/{name}") or there and (name not in there or name not in pushed | planned):
        return f"{name} is a tag or a branch on {remote} that this run neither pushed nor plans; {ONE_BRANCH}"
    if not commit or recorder.commit_of(top, commit) != commit:
        return "name the full commit to push with --commit"
    # A new branch starts from what the remote's default and base branches already hold.
    published = guarded(run, refs, default, known)
    base = [refs[name]] if name in refs else published
    if not all(recorder.commit_of(top, c) for c in base):
        return f"fetch from {remote} first, so the commits this push brings can be told from those already there"
    held, work = known_here(top, base + published), recorded(run, top, published)
    # integrate took local copies on trust, so what lies under recorded work must be on the remote too, or be such work.
    late = (stray(run, top, commit, held + ends(top, work))
            or stray(run, top, commit, held + known_here(top, [refs[b] for b in pushed if b in refs]), own(top, work)))
    return late and (f"this push brings {late[:12]}, which is neither on {remote}'s target or base branches nor recorded "
                     "work. Record it as a task's work with integrate, bring a checked branch in with --intend merge, or ask for the owner's grant")


def ci_fault(text, head):
    """Why this is not CI's result for the head with every check passed, or None."""
    def once(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("a name given twice")
        return dict(pairs)
    try:
        found = json.loads(text or "", object_pairs_hook=once)
    except ValueError:
        found = None
    found = found if isinstance(found, dict) else {}
    checks, source = found.get("checks"), found.get("source")
    if (found.get("commit") == head and isinstance(source, str) and source.strip() and isinstance(checks, dict) and checks
            and all(result == "passed" for result in checks.values())):
        return None
    return f"give the CI result that shows every check of {head[:12]} passed with --ci-passed, as {CI}"


def checked(run, row, tip, top):
    """The full commits holding tip at which a verifier that did none of the task's work passed its latest attempt."""
    if not run.passed(row):
        return []
    workers, found = {entry["agentId"] for entry in row["history"]}, []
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
        if named and recorder.commit_of(top, named) == named and inside(top, tip, named):
            found.append(named)
    return found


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
    if why := ci_fault(merge.get("ci"), head):
        return why
    if not (seen := heads(top, remote)) or not seen[1]:
        return UNREAD
    refs, default, _ = seen
    if why := reserved(run, into, known, default):
        return why
    pushed = ours(run, data, remote, known)[0]
    pushed |= {bare(row["branch"], known) for row in run.rows.values() if row["whereabouts"] == "branch"}
    if into not in pushed or into not in refs:
        return f"{into} is not a branch this run pushed; {NEEDS_GRANT}"
    if refs.get(source) != head:
        return f"{source} is not at {head[:12]} on {remote}; pass its head there, with the CI result for that commit"
    if recorder.commit_of(top, head) != head or not recorder.commit_of(top, refs[into]):
        return f"fetch {source} and {into} from {remote} first"
    if (recorder.git(top, "rev-parse", "--is-shallow-repository") or "").strip() != "false":
        return "this checkout lacks the full history; run git fetch --unshallow first"
    owned, proven = False, []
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
        if not (named := checked(run, row, tip, top)):
            return (f"{source} holds the work of {name}, which has no passed independent check of that work on record that "
                    "names the full commit it checked; have the head checked")
        owned, proven = True, proven + named
    if not owned:
        return f"{source} holds no commit this run recorded for a task; {NEEDS_GRANT}"
    extra = outside(top, head, [refs[into], *proven])
    if extra is None or extra:
        return (f"{source} brings {(extra or ['unknown'])[0][:12]}, which is inside no commit a passed check named; have an "
                f"independent check pass at the head {head}, or ask for the owner's grant")
    return None


def authorize(run, data, action, target, grants, merge, lapsed):
    """lifecycle.authorize for the lead's own effects, with the kickoff answers. lapsed is what standing found.
    (allowed, why, grant ID)."""
    if action not in FLAGS or answers(run) is None:
        allowed, why, grant = lifecycle.authorize(None, action, target, grants)
        if action in FLAGS and not allowed and not grant:
            why += f". This run began before kickoff answers counted. {ON_A_CARD}"
        return allowed, why, grant
    top = recorder.top_of(run.meta["root"])
    known = remotes(top)
    reach = [(action, target)]
    if action == "merge":  # A merge into a branch pushes to it.
        reach += [("merge", merge["source"] or target), ("push", target)]
    for effect, branch in reach:
        for grant in grants:
            if grant["effect"] == "deny" and hits(grant, effect, branch, known):
                allowed, why, ident = lifecycle.authorize(None, effect, grant["target"], [grant])
                if ident:
                    return allowed, why, ident
    grants = [{**g, "target": target} if g["effect"] == "allow" and g["revoked"] and hits(g, action, target, known) else g
              for g in grants]
    settled, _ = within(run, run.meta["authority"], lapsed)
    allowed, why, grant = lifecycle.authorize(None, action, target, grants, legacy=settled)
    if not allowed and not grant and not settled.get(FLAGS[action]):
        if FLAGS[action] in lapsed and within(run, run.meta["authority"])[0].get(FLAGS[action]):
            why = f"{lapsed[FLAGS[action]]}, and {why}. {ON_A_CARD}"
        elif run.plan["authority"].get(FLAGS[action]):
            why += f". {ASK_AGAIN}"
        elif action == "merge":
            why = f"plan.json authority.mergeStack is not true, and {why}"
    if allowed and not grant:
        fault = (merge_fault(run, data, top, target, known, merge) if action == "merge" else
                 push_fault(run, data, top, target, known, merge["commit"]) if action == "push" else None)
        if fault:
            return False, fault, None
    return allowed, why, grant
