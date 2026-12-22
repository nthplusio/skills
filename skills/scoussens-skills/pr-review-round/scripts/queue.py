#!/usr/bin/env python3
"""queue.py <base-branch> [--save-scope <file> | --scope <file>]
queue.py <base-branch> --scope <file> --next --authority <authority.json>

The triage pass. Every open non-draft PR against <base>, oldest first, with the
facts that decide what you do next: who is actually blocking (you or the
author), whether CI is even meaningful yet, how risky the changed paths are,
where your own review stands against the live head, and what changed since
your last saved assessment.

The "Related PRs" lines name pairs that share changed files or name each
other. Judge each pair -- supersedes, duplicates, conflicts, depends on, or
independent -- before giving either PR a verdict; the scope file's sibling
`<scope>.related.json` keeps them, and `ledger.py end` holds the round until
each pair has a relation on an assessment. The base-overlap lines name files
the base changed since a PR branched: leads for a PR the base already landed
and for silent reverts.

The last lines name open PRs that request your review and are not in the table,
because they target another base or are still drafts. They are not in scope: a
round covers one base, and the lines give the command that starts a round on
each other base.

Run it at the start of a round with --save-scope, and again before the report
with --scope: drafts get marked ready and PRs open while you review, and the
second run names the PRs that JOINED or LEFT. Reviewing in creation order
matters -- the oldest PRs have the most accumulated review history to
reconcile, and merging them first is what stops the queue growing.

With --next it prints the round's work list instead of the table, read-only:
each scoped PR that has an action left for the round under its authority file
and saved assessments, then each scoped PR with an owner decision waiting on
you, then each scoped PR waiting on someone else, then the PRs that JOINED or
LEFT. Owner decisions split as `ledger.py waiting` splits them. A JOINED PR
stays outside the round until a new intake answer adds it. With no action left
it prints "settled". A settle or watch round runs it on every wake and acts
only on what it lists. When the list matches the last one printed for the
round, it prints only "unchanged".
"""
import argparse, json, re, shlex, subprocess, sys, time
from pathlib import Path
from review_requests import collect, reconcile, effective_reviews
from ledger import (OWNED, assessments, check_authority, gh_said, handled_requests, me, open_round,
                    repo_slug, state_dir, target_state, unresolved, waiting, writes)
from freshness import Stale, classify, live_from_view
from review_config import resolve as review_config
from branch_rules import gate_lines, requires_merge_queue, review_rules
from stacks import stack_of, label as stack_label, missing_members
from reapprove import check as reapprove_check
from findings import superseded_bot_reviews
from merge_queue import queue_state, last_queue_event
import related

# Two phases on purpose. Asking for `files` + `statusCheckRollup` across a
# whole PR list makes GitHub's GraphQL endpoint 504 once the queue gets big --
# so the list call stays cheap and the heavy per-PR fields are fetched one at a
# time, where a single failure degrades one row instead of the whole run.
LIST_FIELDS = ("number,title,author,createdAt,isDraft,reviewDecision,"
               "mergeable,mergeStateStatus,additions,deletions,changedFiles,"
               "autoMergeRequest,headRefOid,baseRefOid,updatedAt,headRefName,isCrossRepository,baseRefName,id")
DETAIL_FIELDS = "files,statusCheckRollup,body"

# Risk tiers drive review depth. Classify by the *riskiest* path in the diff:
# a PR touching a migration and a stylesheet is a DATA PR, not a WEB one.
#
# These patterns are deliberately generic — they are the vocabulary most stacks
# share, not one repo's layout. Add your repo's own names (a migration prefix,
# an ORM class, a package dir) in `.pr-review-tiers.json` at the repo root:
#
#     {"DATA": ["V001__", "db/specs/"], "API": ["BaseCrud"]}
#
# The point is the OTHER count printed at the end. Tier-driven depth is this
# script's whole purpose, so a queue where most PRs land in OTHER means the
# patterns do not fit this repo and the depth column should not be trusted --
# far better to say so than to let every PR quietly read as low risk.
# Anchor every pattern that could appear inside a longer word: a bare "entity"
# matches "identity" and files an auth change as DATA. Prefer "/entities/" to
# "entity", "/seed/" to "seed".
#
# Order is load-bearing: the first match wins, so the stricter tier must come
# first. DATA before AUTH is deliberate — auth vocabulary ("secret", "token")
# appears incidentally across a large diff, while a migration path does not.
TIERS = [
    ("DATA",  ("migration", "/seed/", "schema.sql", "/store/", "store.py",
               "/mongo/", "/models/", "/entities/", "/repositories/")),
    ("AUTH",  ("auth", "jwt", "principal", "licens", "billing", "entitlement",
               "secret", "middleware", "token", "permission", "session",
               "credential")),
    ("API",   ("routers/", "/services/", "/handlers/", "/controllers/",
               "sql_quer", "/queries/", "query_builder", "/api/", "packages/",
               "/jobs/", "/dags/", "/cron")),
    ("INFRA", ("/terraform/", ".github/workflows/", "Dockerfile",
               "docker-compose", "/infra/", "/deploy", "/helm/", ".tf")),
    ("WEB",   ("/web/", "/frontend/", "/ui/", ".tsx", ".jsx", ".vue",
               ".svelte", ".css", ".scss")),
]


def load_overrides(path=".pr-review-tiers.json"):
    """Repo-supplied patterns, merged onto the generic ones. Absent is normal."""
    try:
        with open(path) as f:
            extra = json.load(f)
    except (OSError, ValueError):
        return TIERS
    merged = []
    for name, pats in TIERS:
        merged.append((name, tuple(pats) + tuple(extra.get(name) or ())))
    return merged


def tier(paths, tiers=None):
    joined = " ".join(paths).lower()
    for name, pats in (tiers or TIERS):
        if any(p.lower() in joined for p in pats):
            return name
    if paths and all(p.endswith((".md", ".json", ".html")) or "docs/" in p for p in paths):
        return "DOCS"
    return "OTHER"


def auto_of(pr):
    """AUTO means the author enabled auto-merge, so your approval is the merge
    action -- GitHub enqueues the moment the review gate clears, with no merge
    command from you. Read this column before approving, not after."""
    return "AUTO" if pr.get("autoMergeRequest") else "-"


def blocker_of(pr, red, mine=None):
    """Who has to act. This is the most useful column: a conflict or a stale
    branch is the author's problem and approving does not clear it, so those
    must never be answered with 'request changes'. An approval of yours at the
    head that leaves the PR REVIEW_REQUIRED needs someone else, not you again. Behind a base that requires a
    merge queue (`_queue_base`) is nobody's work: the queue tests the PR on the latest base."""
    ms, rd = pr["mergeStateStatus"], pr.get("reviewDecision")
    if ms in ("DIRTY", "CONFLICTING"):
        return "AUTHOR: conflicts"
    if ms == "BEHIND" and not pr.get("_queue_base"):
        return "AUTHOR: behind base"
    if red:
        return "AUTHOR: red CI"
    if rd == "CHANGES_REQUESTED":
        return "REVIEW: changes-req"
    if rd == "APPROVED" and ms in ("CLEAN", "BEHIND"):
        return "-> MERGEABLE NOW"
    if rd == "REVIEW_REQUIRED" and mine == "approved at head":
        return "REVIEW: another approver"
    return "REVIEW: needs review"


def checks_of(p):
    """(failed, pending, stale) checks in the PR's status rollup. A failure whose run was triggered before the
    PR's latest base change (`_base_changed`, from the timeline) is stale: it judged a PR that no longer exists.
    A rerun replays the event that created its run, so `_run_created`, the run's creation, beats the attempt's
    `startedAt`."""
    state = lambda c: c.get("conclusion") or c.get("state")
    checks = p.get("statusCheckRollup") or []
    failed = [c for c in checks if state(c) in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT")]
    moved = p.get("_base_changed") or ""
    stale = [c for c in failed
             if moved and (c.get("_run_created") or c.get("startedAt") or c.get("completedAt") or moved) < moved]
    return ([c for c in failed if c not in stale], [c for c in checks if state(c) in ("PENDING", "IN_PROGRESS", "QUEUED", None, "")],
            stale)


RUN = re.compile(r"/actions/runs/(\d+)")


def run_created(slug, check):
    """When the GitHub Actions run behind a check was created. Unlike `run_started_at`, `created_at` stays
    fixed across reruns, which replay the run's original event. None for a check that is not an Actions run."""
    run = RUN.search(check.get("detailsUrl") or check.get("targetUrl") or "")
    return (gh_json(["gh", "api", f"repos/{slug}/actions/runs/{run[1]}"]) or {}).get("created_at") if run else None


def rerun_line(check, moved):
    """A stale failure. A rerun replays the run's original event, from before the base change, so only a new
    event (a push, or closing and reopening the PR) runs the check against the current base."""
    name = check.get("name") or check.get("context") or "check"
    return (f"stale check: {name}" + (f' ({check["workflowName"]})' if check.get("workflowName") else "")
            + f" ran for an event from before the base changed at {moved}, so it is not red CI. A rerun replays "
            "that event; a new push or closing and reopening the PR runs it against the current base")


def round_work(p, saved, mine, look, requests, stacked, own, allowed, base_only, stale, queued, login):
    """What the round can still do on one scoped PR, what it waits on you for, and who else it waits on:
    (actions, asks, waits). An owner decision is yours by `ledger.waiting`'s rule for `login`.

    `allowed(action)` asks the authority file; `base_only(since)` and `stale()` read the forge, so they run
    only where the answer matters. `base_only` checks since the round's approval, or since `since`; `stale()`
    returns freshness.py's Stale verdict or None; `queued()` reads merge-queue membership."""
    actions, asks, waits = [], [], []
    if requests["unhandled"]:
        actions.append(f'fresh review: record a disposition for {requests["unhandled"]} review request(s)')
    if requests.get("waiting_on_others"):
        waits.append("reviewer: requested from " + ", ".join(requests["waiting_on_others"]) + "; the round does not answer it")
    if requests["coverage"] != "complete":
        waits.append("unknown: request coverage (" + ", ".join(requests["gaps"]) + "); report it")
    if actions or requests["coverage"] != "complete":
        return actions, asks, waits
    if p.get("_degraded"):
        return actions + ["read it again: its files and checks were unreadable"], asks, waits
    if p.get("_merge_base_dismissed"):
        return actions, asks, waits + ["author: merge the base; GitHub dismisses approvals while the merge base moves"]
    if look in ("new", "HEAD MOVED"):
        if mine in ("DISMISSED", "approved at old head") and allowed("reapprove") and base_only(None):
            actions.append("reapprove: only clean base merges since the round's approval")
        elif look == "HEAD MOVED" and base_only(saved["head"]):
            actions.append(f'carry: only clean base merges since the assessment; reapprove.py {p["number"]} --carry')
        else:
            actions.append("review: no saved assessment" if look == "new"
                           else f'review at new head {p["headRefOid"][:9]}')
        return actions, asks, waits
    verdict = stale() if look in ("base moved", "discussion changed") else None
    if verdict:
        # Carry refuses every reason but new discussion, so only that gets the carry offer.
        carry = (f'; or read it and, when the review holds, reapprove.py {p["number"]} --carry --read "<why>"'
                 if verdict.readable else "")
        return actions + ["review again: " + "; ".join(verdict.reasons) + carry], asks, waits
    red, pending, rerun = checks_of(p)
    waits += [rerun_line(c, p["_base_changed"]) for c in rerun]
    blocker = blocker_of(p, red, mine)
    author = blocker.startswith("AUTHOR:")
    if blocker == "AUTHOR: behind base" and allowed("update-branch") and not p.get("_last_push_rule"):
        actions.append("update the branch: branch_write.py update-branch")
    elif blocker == "AUTHOR: behind base" and allowed("update-branch"):
        waits.append("author: behind base; merge it yourself, because the base requires approval of the last push "
                     "from someone other than its pusher and the round's update would block its own approval")
    elif author:
        waits.append("author: " + blocker.split(": ", 1)[1])
    elif pending:
        waits.append(f"CI pending: {len(pending)} check(s)")
    blocking = unresolved(saved)
    for g in waiting([saved], login):
        (asks if g["mine"] else waits).append(f'owner decision {g["key"]} ({g["owner"]})'
                                              + ("; ask it with ledger.py waiting" if g["mine"] else ""))
    waits += [f'{d["owner"]}: {d["unblock"]}' for d in blocking if d["kind"] not in OWNED or d.get("rejected")]
    if blocking:
        return actions, asks, waits
    for review in p.get("_stale_bot", []):
        why = (f'{review["user"]["login"]}\'s changes request at {review["commit_id"][:9]} still blocks after its '
               "COMMENT review at the head")
        if allowed("dismiss-bot"):
            actions.append(f'dismiss-bot: {why}; draft verified_findings with findings.py {p["number"]} --draft '
                           f'{review["id"]}, confirm each at the head, then review_write.py dismiss --review-id {review["id"]}')
        else:
            waits.append(f"owner: {why}; dismissing it needs the dismiss-bot-review policy on auto or a grant")
    answered = any((d.get("waiver") or {}).get("answer") for d in saved["decisions"])
    # An approval the round owes is its work whatever the author's auto-merge: with auto-merge on, it is the merge.
    owed = not author and not own and mine != "approved at head" and p.get("reviewDecision") != "APPROVED"
    if owed and allowed("approve"):
        actions.append(("decision answered: " if answered else "land: ") + "approve, then auto-merge")
    elif p.get("autoMergeRequest"):
        waits.append("GitHub: auto-merge is on; required checks and the merge queue decide")
    elif author:
        pass  # nothing lands until the branch changes, and that is a new head to review
    elif p.get("_readded") or queued():
        waits.append("GitHub: in the merge queue")
    elif p.get("reviewDecision") == "APPROVED":
        if (stacked or {}).get("kind") == "branch":
            parent = stacked["entries"][0]["number"]
            waits.append(f"#{parent}: based on its branch; lands after #{parent} merges and GitHub retargets it")
        elif stacked and allowed("enqueue"):
            actions.append("land: approved stack layer; land.py --enqueue --stack-method")
        elif stacked:
            waits.append("owner: approved stack layer; landing it with land.py --enqueue needs a merge grant")
        elif p.get("_dequeued") == "failed_checks":
            # The sweep would requeue it whatever failed; a flake requeue is the one automatic way back.
            if p.get("_requeued"):
                waits.append("owner: removed from the merge queue again after the round's one flake requeue")
            elif allowed("requeue"):
                actions.append("requeue-flake: removed from the merge queue; with the failing merge-group run's log, "
                               f'land.py --requeue-flake --failure-log <log> {p["number"]}:<head> requeues it once '
                               "if the failure is a listed flake")
            else:
                waits.append("owner: removed from the merge queue for a failing check; the requeue-flake policy is not auto")
        elif p.get("_dequeued"):
            waits.append(f'owner: removed from the merge queue ({p["_dequeued"]}), not for failed checks; a person requeues it')
        elif allowed("sweep-auto-merge"):
            actions.append("sweep: approved with auto-merge off; land.py --enable-auto-merge")
        else:
            waits.append("owner: approved with auto-merge off; the auto-merge-sweep policy is not auto")
    elif own:
        if allowed("land-own-pr"):
            actions.append("land your own PR: land.py --enable-auto-merge checks its four conditions")
        else:
            waits.append("another approver: you cannot approve your own PR; approvers.py names who can")
    elif mine == "approved at head":
        waits.append("another approver: still REVIEW_REQUIRED after the round's approval")
    else:
        waits.append("another approver: nothing unresolved, and this round may not approve")
    return actions, asks, waits


def print_next(prs, scoped, slug, authority, saved, mine, looks, request_states, stacks, login, base, scope, holds=()):
    """The round's work list; prints "settled" when no scoped PR has an action left for the round, and
    only "unchanged" when the list matches the last one printed for this round."""
    def allowed(number, action):
        try:
            check_authority(authority, slug, number, action)
        except ValueError:
            return False
        return True

    def stale(p):
        assessment = saved[p["number"]]
        # The PR's live base, not the saved ref: a stacked PR's base is its parent's branch, then the base it is retargeted to.
        ref = p.get("baseRefName") or (assessment["evidence_inputs"].get("target") or {}).get("ref")
        live = live_from_view({**p, "target": target_state(slug, ref),
                               "queue_state": queue_state(p.get("id"), p["headRefOid"])})
        verdict = classify(assessment, live, policy=review_config(".")["revision"], repo=slug,
                           number=p["number"], writes=writes(slug))
        return verdict if isinstance(verdict, Stale) else None

    from ledger import coverage_status
    rid = (open_round(base, slug) or {}).get("round")
    listed = {p["number"] for p in prs}
    work, yours, others = [], [], []
    for p in (p for p in prs if p["number"] in scoped):
        n = p["number"]
        actions, asks, waits = round_work(
            p, saved.get(n), mine[n], looks[n], request_states[n], stacks.get(n),
            login is not None and p["author"]["login"] == login, lambda action: allowed(n, action),
            lambda since: reapprove_check(slug, n, since)[0]["base_only"], lambda: stale(p),
            lambda: queue_state(p.get("id"), p["headRefOid"]) == "queued", login)
        if (rid and looks[n] in ("unchanged", "base moved", "discussion changed")
                and not request_states[n]["unhandled"] and request_states[n]["coverage"] == "complete"
                and coverage_status(saved.get(n), rid, p["headRefOid"]) == "unreviewed"):
            actions = ["review again: conflicting branch" if p.get("mergeable") == "CONFLICTING"
                       else "revalidate previous assessment or review again before any write"]
        work += [f"  #{n:<6} {'; '.join(actions)}"] if actions else []
        yours += [f"  #{n:<6} {'; '.join(asks)}"] if asks else []
        others += [f"  #{n:<6} {'; '.join(waits)}"] if waits else []
    mode = authority.get("mode", "once")
    joined = [f"#{p['number']}" for p in prs if p["number"] not in scoped]
    lines = [f"Round work on {len(work)} of {len(scoped)} scoped PR(s), run mode {mode}"
             + (f" until {authority['until']}" if mode == "watch" else "") + ":",
             *(work or ["  none"]), *holds, "Waiting on you:", *(yours or ["  none"]),
             "Waiting on someone else:", *(others or ["  none"]),
             "JOINED, outside this round until a new intake answer adds them: " + (", ".join(joined) or "none"),
             "LEFT the queue: " + (", ".join(f"#{n}" for n in scoped if n not in listed) or "none")]
    # The last list, per round, beside the round's other state: an event that changed nothing gets one line.
    last = Path(state_dir(slug)) / "next.json"
    try:
        previous = json.loads(last.read_text())
    except (OSError, ValueError):
        previous = {}
    key = rid or str(scope.resolve())
    if previous.get(key) == lines:
        print("unchanged: the work list matches the last one")
    else:
        print("\n".join(lines))
        last.write_text(json.dumps({**previous, key: lines}))
    if any(state["coverage"] != "complete" for state in request_states.values()):
        print("incomplete: request coverage unknown; reconcile before closing")
    elif not work:
        print("settled: no scoped PR has an action left for the round")


def my_review_of(evidence, login, head):
    """Where your own latest decisive review stands against the live head. A
    dismissed review, or one submitted against an earlier commit, no longer
    covers the code that is there."""
    if not login or "reviews" in evidence.get("failedFetches", []):
        return "?"
    review = effective_reviews(evidence["pr"].get("reviews", [])).get(login)
    if not review:
        return "none"
    if review["state"] == "DISMISSED":
        return "DISMISSED"
    where = "at head" if (review.get("commit_id") or review.get("commitOid")) == head else "at old head"
    return ("approved " if review["state"] == "APPROVED" else "changes-req ") + where


def since_last_look(saved, head, base, updated):
    """Compare the live PR with the last saved assessment, so nobody compares SHAs by hand."""
    if not saved:
        return "new"
    if saved["head"] != head:
        return "HEAD MOVED"
    if saved["base"] != base:
        return "base moved"
    return "unchanged" if saved["evidence_inputs"].get("forge") == updated else "discussion changed"


_gh_error = ""


def gh_json(args, tries=3):
    """gh with a retry. The API 504s under load often enough that a single
    transient failure should not abort a review round."""
    global _gh_error
    for attempt in range(tries):
        r = subprocess.run(args, capture_output=True, text=True)
        _gh_error = r.stderr
        if r.returncode == 0:
            try:
                return json.loads(r.stdout)
            except json.JSONDecodeError:
                pass
        if attempt < tries - 1:
            time.sleep(2 * (attempt + 1))
    return None


def requested_elsewhere(shown, base):
    """Open PRs asking for your review that the table cannot show: (other bases, drafts on <base>).
    None when the search failed or hit its limit."""
    found = gh_json(["gh", "pr", "list", "--state", "open", "--search", "review-requested:@me",
                     "--limit", "100", "--json", "number,baseRefName,isDraft"])
    if not isinstance(found, list) or len(found) >= 100:
        return None
    hidden = sorted((p for p in found if p["number"] not in shown), key=lambda p: p["number"])
    return ([p for p in hidden if p["baseRefName"] != base], [p for p in hidden if p["baseRefName"] == base])


def base_changes(slug, pr):
    """Files and commit headlines on the base since this PR branched; None when unreadable."""
    return gh_json(["gh", "api", f'repos/{slug}/compare/{pr["headRefOid"]}...{pr["baseRefOid"]}', "--jq",
                    '{files: [.files[]?.filename], commits: [.commits[]?.commit.message | split("\\n")[0]],'
                    ' truncated: ((.files | length) >= 300 or .total_commits > (.commits | length))}'])


def request_label(state):
    active = [r for r in state["requests"] if r["outstanding"]]
    label = "Review requested again" if any(r["renewed"] for r in active) else "Review requested" if active else "No request"
    if state["coverage"] != "complete":
        return label + " · UNKNOWN" if active else "Request coverage UNKNOWN"
    return label


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base")
    scope_mode = parser.add_mutually_exclusive_group()
    scope_mode.add_argument("--save-scope", type=Path, help="write the listed PR numbers as the round's scope")
    scope_mode.add_argument("--scope", type=Path, help="name the PRs that joined or left since the saved scope")
    parser.add_argument("--next", action="store_true", help="print the round's work list instead of the table")
    parser.add_argument("--authority", type=Path, help="with --next: the authority file authority.py init wrote")
    args = parser.parse_args()
    if args.next and not (args.scope and args.authority):
        parser.error("--next needs --scope and --authority")
    base = args.base
    if args.save_scope and args.save_scope.exists():
        sys.exit(f"{args.save_scope} already exists; it is the round's original scope. Compare with --scope instead of replacing it")
    scoped = None
    if args.scope:
        try:
            scoped = json.loads(args.scope.read_text())
        except (OSError, ValueError):
            scoped = None
        if not isinstance(scoped, list) or any(type(n) is not int for n in scoped):
            sys.exit(f"{args.scope} is not a readable JSON list of PR numbers; scope comparison unknown")
    if args.next:
        from merge_hold import sweep
        slug = repo_slug()
        if not slug:
            sys.exit("repository unavailable; hold coverage unknown")
        holds = sweep(slug)
    listed = gh_json(["gh", "pr", "list", "--base", base, "--state", "open",
                      "--limit", "200", "--json", LIST_FIELDS])
    if listed is None:
        sys.exit(f"queue unavailable: {gh_said(_gh_error)}; coverage unknown -- check auth and network")
    if len(listed) >= 200:
        sys.exit("queue at collection limit; coverage unknown -- paginate the scope")
    prs = [p for p in listed if not p["isDraft"]]
    if not args.next:
        slug = repo_slug()
    if not slug:
        sys.exit("repository unavailable; request coverage unknown")
    # Upper stack layers target the branch below them, not <base>, so the
    # listing above misses them. Add every open member of a stack rooted on <base>.
    stacks = {p["number"]: stack_of(slug, p["number"]) for p in prs}
    for number in missing_members(stacks.values(), set(stacks), base):
        extra = gh_json(["gh", "pr", "view", str(number), "--json", LIST_FIELDS])
        if not extra or extra.get("number") != number:
            sys.exit(f"stacked PR #{number} unavailable; coverage unknown")
        prs.append(extra)
        stacks[number] = stack_of(slug, number)
    prs.sort(key=lambda p: p["createdAt"])
    authority = None
    if args.next:
        try:
            authority = json.loads(args.authority.read_text())
        except (OSError, ValueError) as error:
            sys.exit(f"could not read the authority file: {error}")
        if authority.get("repository") != slug:
            sys.exit(f"{args.authority} is for {authority.get('repository')}, not {slug}")
        # Only scoped PRs get work; the rest are named as JOINED without reading them further.
        joined = [p for p in prs if p["number"] not in scoped]
        prs = [p for p in prs if p["number"] in scoped]
    for p in prs:
        detail = gh_json(["gh", "pr", "view", str(p["number"]), "--json", DETAIL_FIELDS])
        p.update(detail or {"files": [], "statusCheckRollup": []})
        p["_degraded"] = detail is None

    # Read once per round; unreadable (None) keeps BEHIND as the author's.
    queue_base = requires_merge_queue(slug, base) is True
    # A round that pushes a base merge becomes the last pusher, and under this rule cannot approve what it pushed.
    last_push_rule = (review_rules(slug, base) or {}).get("require_last_push_approval") is True
    for p in prs:
        p["_queue_base"] = queue_base and p.get("baseRefName") == base
        p["_last_push_rule"] = last_push_rule and p.get("baseRefName") == base
    saved = handled_requests(slug)
    assessed = assessments(slug)
    login = me()
    request_states = {}
    stale = {}
    mine = {}
    looks = {}
    for p in prs:
        evidence = collect(slug, p["number"])
        final = gh_json(["gh", "pr", "view", str(p["number"]), "--json", "headRefOid,baseRefOid,updatedAt"])
        if not final or any(p.get(k) != final.get(k) for k in ("headRefOid", "baseRefOid", "updatedAt")):
            evidence["failedFetches"].append("snapshot-consistency")
        # A saved disposition holds for its request event at the assessed head.
        head = (final or p).get("headRefOid")
        markers = [m for m in saved if m["number"] == p["number"]]
        stale[p["number"]] = [m for m in markers if m["head"] != head]
        request_states[p["number"]] = reconcile(evidence, [m for m in markers if m["head"] == head], login)
        mine[p["number"]] = my_review_of(evidence, login, head)
        # GitHub dismisses the round's approval at an unchanged head each time the merge base moves, until the
        # author merges the base, so neither a carry nor another approval sticks.
        review = effective_reviews(evidence["pr"].get("reviews", [])).get(login) if login else None
        p["_merge_base_dismissed"] = bool(review) and review["state"] == "DISMISSED" and review.get("commit_id") == head \
            and any(e.get("event") == "review_dismissed" and (e.get("dismissed_review") or {}).get("review_id") == review.get("id")
                    and e["dismissed_review"].get("dismissal_message") == "The merge-base changed after approval."
                    for e in evidence.get("timeline", []))
        p["_stale_bot"] = superseded_bot_reviews(evidence["pr"].get("reviews", []), head)
        queue_events = [e.get("event") for e in evidence.get("timeline", [])
                        if e.get("event") in ("added_to_merge_queue", "removed_from_merge_queue")]
        # GraphQL also sees a re-add or a push after the removal; an unreadable read keeps the removal.
        last = ((last_queue_event(p.get("id")) or ("removed", None))
                if queue_events[-1:] == ["removed_from_merge_queue"] else (None, None))
        p["_readded"] = last[0] == "added"
        p["_dequeued"] = (last[1] or "reason unreadable") if last[0] == "removed" else None
        p["_requeued"] = any(w.get("number") == p["number"] and w.get("action") == "requeue" for w in writes(slug))
        p["_base_changed"] = max((e.get("created_at") or "" for e in evidence.get("timeline", [])
                                  if e.get("event") in ("base_ref_changed", "automatic_base_change_succeeded")),
                                 default=None)
        if p["_base_changed"]:
            for check in checks_of(p)[0]:  # red by its attempt's start; a rerun may still replay an older event
                check["_run_created"] = run_created(slug, check)
        looks[p["number"]] = since_last_look(assessed.get(p["number"]), head, (final or p).get("baseRefOid"),
                                             (final or p).get("updatedAt"))
    if args.next:
        print_next(prs + joined, scoped, slug, authority, assessed, mine, looks, request_states, stacks, login,
                   base, args.scope, holds)
        return
    tiers = load_overrides()
    print(f"{len(prs)} open non-draft PR(s) targeting {base} or a stack rooted on it, oldest first\n")
    hdr = (f'{"PR":<7}{"OPENED":<12}{"AUTHOR":<18}{"RISK":<7}'
           f'{"SIZE":<13}{"BLOCKER":<26}{"CI":<9}{"AUTO":<6}{"REVIEW STATE":<20}{"MY REVIEW":<25}'
           f'{"SINCE LAST LOOK":<20}{"REQUEST STATE":<24}TITLE')
    print(hdr)
    print("-" * len(hdr))
    for p in prs:
        paths = [f["path"] for f in (p.get("files") or [])]
        red, pend, rerun = checks_of(p)
        if p.get("_degraded"):
            ci = "?"          # detail fetch failed; re-check this row by hand
        else:
            ci = f"{len(red)} RED" if red else (f"{len(pend)} pend" if pend else f"{len(rerun)} stale" if rerun else "green")
        size = f'+{p["additions"]}/-{p["deletions"]}'
        print(f'#{p["number"]:<6}{p["createdAt"][:10]:<12}{p["author"]["login"][:17]:<18}'
              f'{tier(paths, tiers):<7}{size:<13}{blocker_of(p, red, mine[p["number"]]):<26}{ci:<9}'
              f'{auto_of(p):<6}{p.get("reviewDecision") or "UNKNOWN":<20}{mine[p["number"]]:<25}'
              f'{looks[p["number"]]:<20}'
              f'{request_label(request_states[p["number"]]):<24}{p["title"][:46]}')
        stack = stacks.get(p["number"])
        if stack:
            print(f'       {stack_label(stack, p["number"])}'
                  + (' · per-PR auto-merge unavailable; land with land.py --enqueue --stack-method'
                     if stack.get("status") == "stacked" else ' -- re-read before approving or landing'))
        requests = request_states[p["number"]]
        for request in requests["requests"]:
            if request["outstanding"]:
                again = (f'; after an earlier {request["prior_state"]} review by {request["target"][5:]}'
                         if request["prior_state"] else '; requested again' if request["renewed"] else '')
                print(f'       Request {request["event_id"]}: {request["requester"] or "unknown requester"} -> '
                      f'{request["target"]} at {request["at"]}; {request["disposition"]}{again}')
        for marker in stale[p["number"]]:
            print(f'       Previously handled {marker["event_id"]} for {marker["target"]}: '
                  f'{marker["disposition"]} at {marker["at"]} on {marker["head"][:9]}; head moved, assess the request again')
        if requests["gaps"]:
            print('       Request coverage UNKNOWN: ' + ', '.join(requests["gaps"]))

    print(f'\nUnhandled review requests: {sum(s["unhandled"] for s in request_states.values())}; '
          f'unknown coverage on {sum(s["coverage"] != "complete" for s in request_states.values())} PR(s).')

    numbers = [p["number"] for p in prs]
    neighbours = [{"number": p["number"], "paths": [f["path"] for f in (p.get("files") or [])],
                   "text": f'{p["title"]}\n{p.get("body") or ""}'} for p in prs]
    found = related.pairs(neighbours)
    print("\nRelated PRs -- judge each pair before either verdict, and record a relation on either PR's "
          "assessment: " + ("" if found else "none"))
    for entry in found:
        print("  " + related.describe(entry))
    for number, claim in related.outside_claims(neighbours):
        print(f'  #{number} says "{claim}", outside this round -- verify the claim against that PR or issue')
    leads = []
    for p, n in zip(prs, neighbours):
        if p.get("_degraded"):
            leads.append(f'#{p["number"]}  files unknown; base overlap not checked')
            continue
        compare = base_changes(slug, p)
        if compare is None:
            leads.append(f'#{p["number"]}  base comparison unavailable; check by hand')
            continue
        overlap = related.base_overlap(n["paths"], compare)
        if overlap["files"]:
            leads.append(f'#{p["number"]}  {len(overlap["files"])} file(s): ' + ", ".join(overlap["files"][:3])
                         + (" ..." if len(overlap["files"]) > 3 else "")
                         + (" · merged since it branched: " + ", ".join(f"#{m}" for m in overlap["prs"][-5:])
                            + (f' (+{len(overlap["prs"]) - 5})' if len(overlap["prs"]) > 5 else "")
                            if overlap["prs"] else "")
                         + (" · comparison truncated" if overlap["truncated"] else ""))
    if leads:
        print("Base changed these PRs' files since they branched -- check whether the base already did this "
              "work, and for silent reverts:")
        for lead in leads:
            print("  " + lead)
    uncovered = ("DISMISSED", "approved at old head", "changes-req at old head")
    again = []
    for n in numbers:
        why = [w for w in (looks[n], mine[n]) if w == "HEAD MOVED" or w in uncovered]
        # The git check runs only where the round's approval no longer covers the head.
        if mine[n] in ("DISMISSED", "approved at old head") and reapprove_check(slug, n)[0]["base_only"]:
            why.append("REAPPROVE: base only")
        if why:
            again.append(f'#{n} ({", ".join(why)})')
    if again:
        print("Look again -- the head moved since your saved assessment, or your review no longer "
              "covers the head: " + ", ".join(again))
        if any("REAPPROVE: base only" in line for line in again):
            print("  REAPPROVE: base only -- only clean base merges since the round's approval. With "
                  "reapprove-base-only on auto, carry the assessment with reapprove.py <n> --carry and post "
                  "review_write.py reapprove; anything else gets a normal review.")
    gated = [p for p in prs
             if mine[p["number"]] == "approved at head" and p.get("reviewDecision") == "REVIEW_REQUIRED"]
    if gated:
        print("Approved by you at head and still REVIEW_REQUIRED -- name another approver: "
              + ", ".join(f'#{p["number"]}' for p in gated))
        for line in gate_lines(slug, base, login, {p["number"]: p.get("headRefName") for p in gated
                                                   if not p.get("isCrossRepository")}):
            print("  " + line)
    # The auto-merge-sweep candidates: approved by anyone, auto-merge off, not a stack member.
    sweep = [f'#{p["number"]}' for p in prs if p.get("reviewDecision") == "APPROVED"
             and not p.get("autoMergeRequest") and not stacks.get(p["number"])
             and queue_state(p.get("id"), p.get("headRefOid")) != "queued"]
    if sweep:
        print("Approved with auto-merge off -- with the auto-merge-sweep policy on auto, run land.py "
              "--enable-auto-merge on each one your assessment clears: " + ", ".join(sweep))
    if login is None:
        print("!! reviewer login unavailable (`gh api user` failed); MY REVIEW is unknown, check your reviews by hand")

    if args.save_scope:
        args.save_scope.write_text(json.dumps(numbers) + "\n")
        print(f"\nSaved the round's scope: {len(numbers)} PR(s) -> {args.save_scope}")
    if args.save_scope or args.scope:
        # A pair the round judges has at least one PR in its scope; two PRs that both JOINED later are not its work.
        within = set(numbers if args.save_scope else scoped)
        mine = [e for e in found if within & set(e["prs"])]
        print(f"Related pairs to judge -> {related.save(args.save_scope or args.scope, mine)}")
    if scoped is not None:
        joined = [f"#{n}" for n in numbers if n not in scoped]
        left = []
        for n in (n for n in scoped if n not in numbers):
            snap = gh_json(["gh", "pr", "view", str(n), "--json", "number,state,isDraft"])
            if not snap or snap.get("number") != n:
                why = "state unknown"
            elif snap.get("state") != "OPEN":
                why = snap["state"].lower()
            else:
                why = "draft" if snap.get("isDraft") else "open, no longer listed"
            left.append(f"#{n} ({why})")
        print(f"\nScope {args.scope}: {len(scoped)} PR(s) saved, {len(numbers)} listed now.")
        print("JOINED after the scope snapshot: " + (", ".join(joined) + " -- not reviewed; next intake" if joined else "none"))
        print("LEFT the queue: " + (", ".join(left) if left else "none"))

    elsewhere = requested_elsewhere(set(numbers), base)
    if elsewhere is None:
        print("\n!! could not list review requests outside this table (search failed or hit its limit); coverage unknown")
    elif any(elsewhere):
        other, drafts = elsewhere
        print("\nReview requested from you outside this table -- not in this round's scope; report them:")
        if other:
            print("  other base: " + ", ".join(f'#{p["number"]} -> {p["baseRefName"]}' + (" (draft)" if p["isDraft"] else "")
                                               for p in other))
            # A round covers one base, so a ready PR on another base gets a round of its own.
            for branch in sorted({p["baseRefName"] for p in other if not p["isDraft"]}):
                ready = ", ".join(f'#{p["number"]}' for p in other if p["baseRefName"] == branch and not p["isDraft"])
                print(f"    -> review {ready} in a round on that base, with its own scope and assessments file: "
                      f"ledger.py start {shlex.quote(branch)}")
        if drafts:
            print(f"  not listed on {base}: " + ", ".join(
                f'#{p["number"]} ' + ("(draft)" if p["isDraft"] else "(ready since the listing; run queue.py again)")
                for p in drafts))
    else:
        print("\nReview requested from you outside this table: none")

    others = [p["number"] for p in prs
              if tier([f["path"] for f in (p.get("files") or [])], tiers) == "OTHER"]
    if others and len(others) >= max(2, len(prs) // 3):
        print(f"\n!! {len(others)} of {len(prs)} PR(s) classified OTHER: "
              f"{', '.join('#%d' % n for n in others)}")
        print("   The tier patterns do not fit this repo, so the RISK column is not a")
        print("   reliable depth signal. Add this repo's own path names to")
        print("   .pr-review-tiers.json, or choose depth by reading the diff instead.")

    print("""
RISK -> depth   DATA/AUTH  full independent trace; check migrations and reverts
                API/INFRA  verify open findings, then trace the changed logic
                WEB        verify findings, check key logic in both directions
                DOCS       check the claims actually match the diff

BLOCKER         AUTHOR:*   propose approval when CODE is ready, with a conflict
                           note. Post only with authority for each action.
                           Requesting changes for a conflict just adds noise.
MY REVIEW       Your latest approval, changes request or dismissal against the
                live head. DISMISSED and 'at old head' no longer cover this code.
SINCE LAST LOOK Compared with your last saved assessment. HEAD MOVED invalidates
                its code claims; 'discussion changed' means refresh comments,
                issue evidence and owner decisions before reusing the verdict.
AUTO            Approval can release auto-merge; that is the intended path
                when approvals are in scope. Dismissal still needs merge
                authority. Re-read auto-merge and the verified head
                before writing. AUTO is not queue membership; confirm actual
                queue/merge state with `land.py --watch <n>`, which only polls.

RELATED         A PR can be correct and still wrong to merge. Before either
                verdict, decide whether one supersedes or duplicates the
                other, they conflict, one depends on the other, or they are
                independent. A superseded or duplicate PR is never ready.

STACK           Upper layers target the branch below them; review each layer's
                own diff. GitHub refuses auto-merge for stack members, and
                landing one also lands every unmerged PR below it.

CI              'N RED' is not automatically the author's fault: a failing
                review/lint job is sometimes the reviewer tooling erroring out,
                not a finding. Read the job before you attribute it.""")


if __name__ == "__main__":
    main()
