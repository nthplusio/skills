"""What the owner's kickoff answers let a run push, open and merge without a separate grant.

lifecycle.authorize decides grants and prohibitions. This module adds what a grant never needed: a target the kickoff
answers cannot reach, every spelling a prohibition may use, and the proof a merge of stacked work rests on."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import directives
import intake
import kickoff
import lifecycle
import persistence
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
OWNERS = ("the owner started its goal, so only the owner's own answers and grants count in it. Put work another run gave you "
          "in a goal of its own: init without --goal")
TIE = "Run sync --parent-run <workspace of the run above> once that run shows a task dispatched to this lead"
CI = '{"commit": "<full head SHA>", "source": "<link>", "checks": {"<name>": "passed"}}'


def newest_answer(run):
    """The decision whose linked card holds the owner's newest answer to S4, or None."""
    texts, linked = dict(kickoff.PUBLISH), []
    for key in getattr(run, "goal", {}).get("rulings", {}):
        entry = quality.entry(run.ledger, key)
        if entry and any(intake.option_text(option) in texts for option in entry["options"]):
            linked.append((intake.moment(run.goal["rulings"][key]["observation"]["at"]), key))
    return max(linked)[1] if linked else None


def card_answer(run, live):
    """What that answer allows, as {flag: true}, or None when none is linked. One that cannot be verified allows nothing.
    Without live, it counts as the run recorded it, unless a run of its goal noticed since that it no longer holds: a
    lead below cannot read the owner's messages again."""
    if not (newest := newest_answer(run)):
        return None
    try:
        link = run.goal["rulings"][newest]
        if not live and link["observation"]["source"] in intake.noticed(*intake.goal_runs(run)):
            return {}
        proof = directives.authority(run, newest, "design") if live else link["observation"]
        if link["ruling"] != quality.fingerprint(run.ledger, newest) or intake.on_leads_word(run, proof):
            return {}
        return dict(kickoff.PUBLISH).get(intake.option_text(intake.picked(run, proof)), {})
    except Refusal:
        return {}


class Held(NamedTuple):
    """What a run may do now."""
    authority: dict  # the plan's, with each flag of FLAGS as it holds now
    counted: bool = True  # False in a run from before kickoff answers counted, whose lead needs a grant for each
    lost: dict = None  # {flag: why the run above does not hand it down}, None where the owner's answer to this run decides
    stop: str = None  # why nothing is pushed, opened or merged, even on a grant
    above: object = None  # the run above, as its record stands


def now(run, live=True):
    """The one answer to what a run may do now, which every reader takes: what the plan asks for, within the owner's newest
    answer on a card, else what the run above may do now, else, in a run the owner started, what init recorded."""
    asked, lost, above = run.meta["authority"], None, None
    stop = ("the owner cancelled this goal, so nothing is pushed, opened or merged for it"
            if getattr(run, "goal", {}).get("status") == "cancelled" else None)
    allowed = card_answer(run, live)
    if not stop and second_level(run):
        handed, why, stop, above = handed_down(run)
        if allowed is None:
            allowed, lost = handed, why
    elif allowed is None:
        allowed = run.meta.get("kickoffAuthority")
    counted = allowed is not None
    if not counted:  # The other two still tell workers what they may do.
        allowed = {**(asked or {}), "mergeStack": False}
    off = {flag: False for action, flag in FLAGS.items() if (asked or {}).get(flag) and (
        stop or not allowed.get(flag) or prohibited(told(run), reach(action, ""), ()))}
    return Held(asked and {**asked, **off}, counted, lost, stop, above)


def second_level(run):
    """Whether a run above gave this lead its goal. Any later run of it may be at either depth, so the goal's first run tells."""
    return began(run).get("depth", 2) > 1


def began(run):
    """What the run that began this run's goal recorded of itself."""
    return first_run(persistence.records_of(run.workspace), run.goal) if hasattr(run, "goal") else run.meta


def first_run(records, goal):
    """What the run that began this goal recorded of itself, {} when it cannot be read. The goal's ID holds its name."""
    name = goal["id"].removeprefix("imported-") if goal.get("imported") else goal["id"][:-len("-20260101T000000")]
    try:
        return recorder.read_json(Path(records) / name / "state.json", "state.json")["run"]
    except (recorder.Refusal, KeyError, TypeError):
        return {}


def read_above(workspace):
    """(the run in this workspace, why it cannot be read), one of them None."""
    try:
        above = recorder.Run(workspace)
        lifecycle.load(above.workspace)
        return above, None
    except (recorder.Refusal, Refusal, lifecycle.LifecycleError, OSError, ValueError, KeyError, TypeError) as err:
        return None, f"cannot be read: {err}"


def tie(workspace, handle):
    """(all that a run led by handle records of the run above, why nothing): where it is and which tasks it dispatched to
    handle, never what it may do."""
    if not workspace:
        return {}, None
    above, fault = read_above(workspace)
    if fault:
        return {}, f"The record of --parent-run {workspace} {fault}"
    return {"above": str(Path(workspace).resolve()), "aboveTasks": slices(above, handle)}, None


def tie_again(run, workspace):
    """Tie a second-level run that has no task above on record. A recorded tie stays, so no cancel is left behind."""
    if not second_level(run) or run.meta.get("aboveTasks"):
        raise Refusal(f"this run is tied to {run.meta['above']}; a tie to a task is not changed" if run.meta.get("above") else
                      f"--parent-run names the run above a second-level lead's, and this run is not one: {OWNERS}")
    link, fault = tie(workspace, run.meta["writer"])
    if fault or not link["aboveTasks"]:
        raise Refusal(fault or f"the run above, {workspace}, shows no task dispatched to {run.meta['writer']}")
    higher = link["above"]
    while higher:
        if Path(higher) == run.workspace.resolve():
            raise Refusal(f"{workspace} is itself below this run")
        higher = recorder.read_json(Path(higher) / "state.json", "state.json")["run"].get("above")
    run.meta.update(link)


def slices(above, handle, names=None):
    """The tasks, of those named, that the run above now shows as dispatched to this handle."""
    return [name for name, row in above.rows.items() if row["agentId"] == handle and row["handleTerm"] != "lead"
            and handle != above.meta["writer"] and (names is None or name in names)]


def handed_down(run):
    """(what the run above lets this one do now, {flag: why not}, why nothing at all may be done, the run above). A run above
    that can no longer be read may be cancelled, so it stops everything too. Its grants are not handed down."""
    if not (workspace := run.meta.get("above")):
        return {}, dict.fromkeys(FLAGS.values(), f"this run names no run above it, so it holds nothing from one. {TIE}"), None, None
    above, fault = read_above(workspace)
    if fault:
        return {}, {}, (f"the record of the run above, {workspace}, {fault}. Restore it first, since its goal may be "
                        "cancelled"), None
    held, lead = now(above, live=False), run.meta["writer"]
    if held.stop:
        return {}, {}, (f"the owner cancelled the goal of the run above, {workspace}, so nothing is pushed, opened or merged "
                        "below it"), above
    paused, handed = intake.pauses(above, live=False) if hasattr(above, "goal") else {}, {}
    if getattr(above, "goal", {}).get("status", "open") != "open":
        why = "has a goal that is no longer open"
    elif "goal" in paused or above.workspace.name in paused:
        why = "is paused by the owner"
    elif (first := began(run)).get("depth", 1) < 2 or first.get("above", workspace) != workspace:
        why = "is not the run this goal is on record as begun under"
    elif not run.meta.get("aboveTasks"):
        why = f"shows no task dispatched to {lead}. {TIE}"
    elif not slices(above, lead, run.meta["aboveTasks"]):
        why = f"no longer shows this run's task as dispatched to its lead, {lead}"
    else:
        why = "no longer holds {}"
        handed = {flag: True for flag in FLAGS.values() if held.counted and (held.authority or {}).get(flag)}
    return handed, {f: f"the run above, {workspace}, {why.replace('{}', f)}" for f in FLAGS.values() if f not in handed}, None, above


def left_out(run, held):
    """What the plan asks for and the run does not hold, with why, or None."""
    wider = [flag for flag in FLAGS.values() if (run.meta["authority"] or {}).get(flag) and not held.authority[flag]]
    why = [held.stop] if held.stop else dict.fromkeys((held.lost or {}).get(flag, ASK_AGAIN) for flag in wider)
    return f"authority: {', '.join(wider)} not taken. {'; '.join(why)}".replace(" no longer holds ", " does not hold ") if wider else None


def goal_record(records, gid, parent):
    """(what the runs of a goal recorded of the owner's kickoff answers, or None when none did; the tie a later run carries).
    Each later run holds at most what the first did, so together they are the first's. A goal from a run above has none, and only such a goal can be
    tied to a parent."""
    goal = persistence.read_record(persistence.goal_path(records, gid))[0]
    found = [recorder.read_json(ws / "state.json", "state.json")["run"] for ws in persistence.runs_of(records, {gid})[0]
             if (ws / "state.json").exists()]
    second = goal and first_run(records, goal).get("depth", 2) > 1
    if parent and not second:
        raise Refusal(f"--parent-run cannot tie a run of {gid}: {OWNERS}")
    if second:
        tied = max((meta for meta in found if "above" in meta), default={},
                   key=lambda meta: (bool(meta.get("aboveTasks")), meta["startedAt"]))
        return {}, {key: tied[key] for key in ("above", "aboveTasks") if key in tied}
    found = [meta["kickoffAuthority"] for meta in found if "kickoffAuthority" in meta]
    return {flag: True for answer in found for flag, allowed in answer.items() if allowed} if found else None, {}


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


def reach(action, target, source=None):
    """The effects a prohibition may name to stop this one. A merge into a branch pushes to it."""
    return [(action, target), *([("merge", source or target), ("push", target)] if action == "merge" else [])]


def prohibited(grants, effects, known):
    """(why, grant ID) of the first live prohibition on one of these effects, or None. An empty target meets only one that
    covers every branch."""
    for effect, branch in effects:
        for grant in grants:
            if grant["effect"] == "deny" and hits(grant, effect, branch, known):
                _, why, ident = lifecycle.authorize(None, effect, grant["target"], [grant])
                if ident:
                    return why, ident


def told(run):
    """A run's grants and prohibitions as recorded, for a reader that cannot see the owner's messages: a release counts
    only when the run verified it and has not noticed since that it changed."""
    gone = intake.noticed(*intake.goal_runs(run))
    return [{**g, "revoked": None} if g["effect"] == "deny" and g["revoked"] and (
        not g["revoked"].get("observation") or g["revoked"]["source"] in gone) else g
            for g in lifecycle.load(run.workspace)["grants"]]


def spelled(grants, action, target, known):
    """The grants, with a revoked one naming the target in the spelling used now."""
    return [{**g, "target": target} if g["effect"] == "allow" and g["revoked"] and hits(g, action, target, known) else g
            for g in grants]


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


def plan_bases(run, known):
    """The base and pull-request base branches the plan names now."""
    return [bare(run.plan[key], known) for key in ("baseBranch", "prBase") if run.plan.get(key)]


def guarded(run, refs, default, known, bases=None):
    """What the remote's default branch and these base branches, else the plan's, hold."""
    return [refs[b] for b in (default, *(plan_bases(run, known) if bases is None else bases)) if b in refs]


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


def moves(run, top, target, known, commit):
    """(how this push moves a task's own branch to work that is not the task's, the branch that holds it, its head), or None.
    The task's is what lies under its starting commits and what its worker handed off: the commit the handoff names, else
    what the handed-off branch held when integrate read it. The commit integrate recorded for the task is the lead's."""
    remote, name = remote_of(target, known), bare(target, known)
    for row in (r for r in run.rows.values() if bare(r["branch"], known).casefold() == name.casefold()):
        how = f"moves {target}, the branch of {row['name']}, to work its worker did not hand off"
        if not (seen := heads(top, remote)):
            return how, None, commit
        refs, default, _ = seen
        mine = [row["startCommit"], row["headCommit"], *(e["start"] for e in row.get("landed", []))]
        held = known_here(top, [*guarded(run, refs, default, known), *filter(None, [refs.get(name), *mine])])
        others = [(e["start"], e["tip"], e["commit"]) for r in run.rows.values() if r is not row for e in (
            *r.get("landed", []), *([{**r["integration"], "start": r["startCommit"]}] if r["integration"] else []))]
        new, read = outside(top, commit, held), row["integration"] or {}
        if not row["headCommit"] and read.get("tip") and bare(read["ref"], known) == name:
            held.append(read["tip"])
        if new is None or own(top, others) & set(new) or stray(run, top, commit, held):
            return how, next((b for b, head in refs.items() if head == commit and b != name), None), commit


def plain(target, known):
    """A branch however a lead spells it: in any case, with a remote, refs/ or heads/ before it or a slash after it."""
    return re.sub(r"^heads/", "", bare((target or "").casefold().strip("/"), {name.casefold() for name in known}))


def openings(run, data, known):
    """(every pull request with a base that a run of this goal recorded as opened, {head branch: commits} they kept). Each
    has the plan's base branches as its opening found them. One from before those were kept takes them now, on this run's
    record."""
    paths, kept = intake.goal_runs(run), {}
    records = [data, *(lifecycle.load(path) for path in paths[1:])]
    for path, record in zip(paths, records):
        for op in record["operations"]:
            if op["action"] == "open-pr" and op.get("base") and "bases" not in op:
                mine = (op, "bases") if record is data else (data.setdefault("bases", {}), f"{path.name}/{op['id']}")
                if mine[1] not in mine[0]:
                    mine[0][mine[1]] = plan_bases(run, known)
                    lifecycle.save(run.workspace, data)
                op["bases"] = mine[0][mine[1]]
    for branch, commits in (pair for record in records for pair in record.get("heads", {}).items()):
        kept.setdefault(branch, []).extend(commits)
    return [op for record in records for op in record["operations"] if op["action"] == "open-pr" and op.get("base")
            and op["status"] not in ("absent", "failed")], kept


def on_record(run, data, top, name, known):
    """(the heads this goal's runs hold on record for a branch named as plain does, the commits integrate recorded for its
    tasks): what a push to it was authorized for, and what its worker handed off or integrate read there."""
    ops, rows = list(data["operations"]), list(run.rows.values())
    for path in intake.goal_runs(run)[1:]:
        try:
            rows += recorder.read_json(path / "state.json", "state.json")["tasks"] if (path / "state.json").exists() else []
        except recorder.Refusal as err:
            raise Refusal(str(err))
        ops += lifecycle.load(path)["operations"]
    found, landed = [op.get("commit") for op in ops if op["action"] == "push" and plain(op["target"], known) == name], []
    for row in rows:
        last = row.get("integration") or {}
        if name in (plain(row["branch"], known), plain(last.get("ref"), known)):
            work = [*row.get("landed", []), last]
            found += [row.get("headCommit"), *(entry.get("tip") for entry in work)]
            landed += [entry.get("commit") for entry in work]
    return known_here(top, filter(None, found)), set(landed) - {None}


def heads_now(run, data, top, remote, name, known, *commits):
    """{branch: commit} on the remote for the head branch of a pull request, named as plain does. Each is kept on this run's
    record, with every head on_record finds and the commits a push to it is authorized for, so moving the branch hides none."""
    found = {b: c for b, c in (heads(top, remote) or copies(top, remote))[0].items() if plain(b, known) == name}
    kept = data.get("heads", {}).get(name, [])
    seen = (*found.values(), *on_record(run, data, top, name, known)[0], *commits)
    if new := [c for c in dict.fromkeys(seen) if c and c not in kept]:
        data.setdefault("heads", {})[name] = kept + new
        lifecycle.save(run.workspace, data)
    return found


def unfetched(top, remote, commit):
    """The command that brings a commit this checkout lacks, or None when the remote has dropped it: then no complete checkout
    gets it again. Only the remote can say so. Asking downloads what it still has, so that goes to a folder thrown away."""
    if (recorder.git(top, "rev-parse", "--is-shallow-repository") or "").strip() != "false":
        return f"git fetch --unshallow {remote}"
    objects = (recorder.git(top, "rev-parse", "--path-format=absolute", "--git-path", "objects") or "").rstrip("\n")
    with tempfile.TemporaryDirectory() as aside:
        others = os.pathsep.join(filter(None, [objects, os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES")]))
        asked = subprocess.run(
            ["git", "-C", str(top), "fetch", "--dry-run", "--no-tags", "--no-auto-gc", "--no-recurse-submodules", remote, commit],
            capture_output=True, env={**os.environ, "LC_ALL": "C", "GIT_OBJECT_DIRECTORY": aside,
                                      "GIT_ALTERNATE_OBJECT_DIRECTORIES": others})
    gone = re.search(rf"(not our ref|unadvertised object) {commit}", asked.stderr.decode("utf-8", "replace"))
    return None if asked.returncode and gone else f"git fetch {remote} {commit}"


def opened(run, data, top, target, known, commit):
    """(how this push brings commits of an opened pull request to its base, its branch, its head), or None. What the base,
    the default branch, the plan's base branches at the opening or the run's plan record hold is not the pull request's.
    Every head on record counts, wherever the branch points now, until neither this checkout nor the remote has it. The base
    is the lead's word. An opening from before it was asked for names none, and one whose head branch is gone from the remote
    is closed."""
    remote, name = remote_of(target, known), bare(target, known)
    ops, kept = openings(run, data, known)
    found = {(remote_of(op["target"], known), plain(op["target"], known), tuple(op["bases"])) for op in ops
             if plain(op["base"], known) == plain(target, known)}
    if not found or not top or not commit or recorder.commit_of(top, commit) != commit:
        return None
    refs, default = (heads(top, remote) or copies(top, remote))[:2]
    if reserved(run, name, known, default) or name in refs and not recorder.commit_of(top, refs[name]):
        return None  # push_fault says why.
    for at, branch, bases in sorted(found, key=str):
        held = known_here(top, [*guarded(run, refs, default, known, bases), refs.get(name)])
        new = outside(top, commit, held)
        live = heads_now(run, data, top, at, branch, known)
        landed = on_record(run, data, top, branch, known)[1]
        counted = (*live.values(), *data.get("heads", {}).get(branch, ()), *kept.get(branch, ()))
        for head in dict.fromkeys(counted) if live else ():
            source, adds = next((b for b, c in live.items() if c == head), next(iter(live))), outside(top, head, held)
            if adds is None and (command := unfetched(top, at, head)):
                return (f"may bring commits of {source} to {target}, the base of its pull request; fetch {source} at "
                        f"{head[:12]} with `{command}` to see"), source, head
            # Under the lead's merge of this work lies other work too, so that commit counts by itself.
            if new is None or any(not plan_record_only(run, top, c) for c in {*(adds or ()), *landed} & set(new)):
                return f"brings commits of {source} to {target}, the base of its pull request", source, head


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


def authorize(run, data, action, target, grants, merge, held):
    """lifecycle.authorize for the lead's own effects, within held, which now returned. (allowed, why, grant ID)."""
    if action not in FLAGS or not held.counted:
        allowed, why, grant = lifecycle.authorize(None, action, target, grants)
        if action in FLAGS and not allowed and not grant:
            why += f". This run began before kickoff answers counted. {ON_A_CARD}"
        return allowed, why, grant
    top, flag = recorder.top_of(run.meta["root"]), FLAGS[action]
    known, effects = remotes(top), reach(action, target, merge["source"])
    if found := prohibited(grants, effects, known):
        return False, *found
    allowed, why, grant = lifecycle.authorize(None, action, target, spelled(grants, action, target, known), legacy=held.authority)
    above = held.above
    while above:  # The owner's word on this branch to any run above holds here too.
        there = told(above)
        if found := prohibited(there, effects, known):
            return False, f"in the run above, {above.workspace}, {found[0]}", None
        if allowed and not grant and held.lost is not None:
            kept, taken, _ = lifecycle.authorize(None, action, target, spelled(there, action, target, known), legacy={flag: True})
            if not kept:
                return False, f"in the run above, {above.workspace}, {taken}. {ON_A_CARD}", None
        above = now(above, live=False).above
    if not allowed and not grant and not held.authority.get(flag):
        if run.plan["authority"].get(flag):
            why = f"{held.lost[flag]}, and {why}. {ON_A_CARD}" if flag in (held.lost or {}) else f"{why}. {ASK_AGAIN}"
        elif action == "merge":
            why = f"plan.json authority.mergeStack is not true, and {why}"
    if allowed and not grant:
        fault = (merge_fault(run, data, top, target, known, merge) if action == "merge" else
                 push_fault(run, data, top, target, known, merge["commit"]) if action == "push" else None)
        if action == "push" and (moved := opened(run, data, top, target, known, merge["commit"]) or (
                None if fault else moves(run, top, target, known, merge["commit"]))):
            # That lands stacked work, whatever it is called, so it takes what a merge takes.
            how, source, head = moved
            may, fault, _ = lifecycle.authorize(None, "merge", target, grants, legacy=held.authority)
            if may:
                fault = merge_fault(run, data, top, target, known, {"source": source, "commit": head})
            elif not held.authority.get("mergeStack"):
                fault = f"authority.mergeStack is not true, and {fault}"
            fault = f"this push {how}. That is a merge. Use --intend merge: {fault}"
        if fault:
            return False, fault, None
    name = plain(target, known)
    if allowed and action == "push" and top and any(
            plain(op["target"], known) == name for op in openings(run, data, known)[0]):
        heads_now(run, data, top, remote_of(target, known), name, known, merge["commit"])
    return allowed, why, grant
