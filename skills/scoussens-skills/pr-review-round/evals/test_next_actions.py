"""queue.py --next: the work list a settle or watch round acts on, against recorded forge reads and a temporary ledger."""
import os
os.environ["NTHPLUSIO_SKILLS_CONFIG"] = os.devnull  # read no personal config; a test that needs one patches this
import contextlib
import copy
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import authority as authority_script
import freshness
import ledger
from decision_fixtures import assessment, HEAD, BASE, REVISION
from test_owner_decisions import adr_gated

spec = importlib.util.spec_from_file_location("round_queue", SKILL / "scripts/queue.py")
queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(queue)

PENDING = [{"name": "test", "status": "IN_PROGRESS", "conclusion": None}]


def row(number, head=HEAD, decision="REVIEW_REQUIRED", auto=False, checks=(), node=None, **changes):
    return {"number": number, "title": f"PR {number}", "author": {"login": "author"},
            "createdAt": f"2026-11-{number - 10:02d}T12:00:00Z", "isDraft": False, "reviewDecision": decision,
            "headRefOid": head, "baseRefOid": BASE, "updatedAt": REVISION, "mergeStateStatus": "CLEAN",
            "mergeable": "MERGEABLE", "additions": 1, "deletions": 0, "headRefName": f"pr-{number}",
            "isCrossRepository": False, "autoMergeRequest": {"enabledAt": REVISION} if auto else None,
            "_checks": list(checks), **({"id": node} if node else {}), **changes}


def evidence(approved_at=None, others=(), timeline=()):
    """The collected reviews: the reviewer's approval at `approved_at`, or none, then `others`; and the timeline."""
    reviews = [{"id": 1, "state": "APPROVED", "user": {"login": "reviewer"}, "submitted_at": REVISION,
                "commit_id": approved_at}] if approved_at else []
    return {"failedFetches": [], "truncatedSources": [], "timeline": list(timeline), "requestedReviewers": [],
            "pr": {"reviews": reviews + list(others)}}


BOT = {"login": "review-bot[bot]", "type": "Bot"}


def queued_reply(queued, removed=None, rules=()):
    """The merge-queue GraphQL reads: PR node ids in `queued` have an entry at their head; `removed` maps a node
    id to GitHub's reason for its last removal from the queue, or to its queue events and pushes in order: a reason,
    "added" or "pushed". Each read sees the last event of the types it asks for. `rules` is the base's ruleset read."""
    types = {"added": ("ADDED_TO_MERGE_QUEUE_EVENT", "AddedToMergeQueueEvent"),
             "pushed": ("PULL_REQUEST_COMMIT", "PullRequestCommit")}

    def run(command, **kwargs):
        if "/rules/branches/" in command[2]:
            return subprocess.CompletedProcess(command, 0, json.dumps(list(rules)), "")
        node = next(a.split("=", 1)[1] for a in command if a.startswith("id="))
        if "timelineItems" in command[4]:
            events = (removed or {}).get(node) or []
            seen = [e for e in ([events] if isinstance(events, str) else events)
                    if types.get(e, ("REMOVED_FROM_MERGE_QUEUE_EVENT",))[0] in command[4]]
            last = seen[-1] if seen else None
            event = ({"__typename": types[last][1]} if last in types
                     else {"__typename": "RemovedFromMergeQueueEvent", "reason": last} if last else None)
            payload = {"data": {"node": {"timelineItems": {"nodes": [event] if event else []}}}}
            return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")
        entry = {"id": "entry", "state": "QUEUED", "position": 1} if node in queued else None
        payload = {"data": {"node": {"headRefOid": HEAD, "mergeQueueEntry": entry}}}
        return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")
    return run


class NextActionTests(unittest.TestCase):
    def setUp(self):
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.tmp = Path(state.name)
        for active in (patch.dict(os.environ, XDG_STATE_HOME=state.name),
                       patch.object(ledger, "repo_slug", return_value="owner/repo")):
            active.start()
            self.addCleanup(active.stop)
        self.round = ledger.round_start("main", "owner/repo")

    def save(self, *items):
        for item in items:
            ledger.record_assessment(self.round, item, "owner/repo")

    def next_actions(self, rows, scope, reviews=None, base_only=(), policies=None, others=None, timeline=None,
                     queued=(), runs=None, forge=None, target=BASE, removed=None,
                     rules=(), level="review"):
        """Run `queue.py main --scope --next --authority` against these listed rows; returns what it printed.
        `others` and `timeline` map a PR to more reviews and to timeline events; `queued` names merge-queue nodes,
        and `removed` maps a node to GitHub's reason for its last merge queue removal;
        `runs` maps an Actions run id to its `gh api repos/.../actions/runs/<id>` payload; `forge` maps a REST
        route fragment to what freshness.py reads there, first match wins; `target` is the base branch tip.
        `self.slept` counts freshness.py's waits for GitHub to compute mergeability; `rules` is the base's rulesets; `level` is the round's level."""
        (self.tmp / "scope.json").write_text(json.dumps(scope))
        record = authority_script.build("owner/repo", scope, {"level": level, "approvals": True, "mode": "settle",
                                                               "instruction": "settle it", "policies": policies or {}}, {})
        (self.tmp / "authority.json").write_text(json.dumps(record))
        scoped = [r for r in rows if r["number"] in scope]
        reads = [copy.deepcopy(rows)]
        reads += [{"files": [{"path": "src/app.py"}], "statusCheckRollup": r["_checks"], "body": ""} for r in scoped]
        reads += [{k: r[k] for k in ("headRefOid", "baseRefOid", "updatedAt")} for r in scoped]
        output = io.StringIO()
        reads = iter(reads)
        read = lambda args, **kwargs: ((runs or {})[args[2].rsplit("/", 1)[1]] if "/actions/runs/" in args[-1]
                                       else next(reads))
        with patch.object(sys, "argv", ["queue.py", "main", "--scope", str(self.tmp / "scope.json"), "--next",
                                        "--authority", str(self.tmp / "authority.json")]), \
                patch.object(queue, "gh_json", side_effect=read), \
                patch.object(queue, "repo_slug", return_value="owner/repo"), \
                patch.object(queue, "handled_requests", return_value=[]), \
                patch.object(queue, "me", return_value="reviewer"), \
                patch.object(queue, "stack_of", return_value=None), \
                patch.object(queue, "collect", side_effect=lambda slug, n: evidence(
                    (reviews or {}).get(n), (others or {}).get(n, ()), (timeline or {}).get(n, ()))), \
                patch.object(subprocess, "run", side_effect=queued_reply(queued, removed, rules)), \
                patch.object(queue, "reapprove_check", side_effect=lambda slug, n, since=None: ({"base_only": n in base_only}, None)), \
                patch.object(queue, "target_state", side_effect=lambda slug, ref: {"ref": ref, "sha": target}), \
                patch.object(freshness, "_api", side_effect=lambda path, paginate=False: next(
                    v for k, v in (forge or {}).items() if k in path)), \
                patch.object(freshness.time, "sleep") as self.slept, \
                contextlib.redirect_stdout(output):
            queue.main()
        return output.getvalue()

    def sections(self, text):
        work = text.split("Waiting on")[0]
        waiting = text.split("Waiting on someone else:")[1].split("JOINED")[0]
        return work, waiting

    def yours(self, text):
        return text.split("Waiting on you:")[1].split("Waiting on someone else:")[0]

    def test_same_head_request_overrides_carry_and_unknown_cannot_settle(self):
        import brief
        self.save(adr_gated(20))
        request = evidence(HEAD, timeline=[dict(event="review_requested", id=8,
                           requested_reviewer="reviewer", created_at="2026-12-15T12:00:00Z")])
        request["requestedReviewers"] = ["user:reviewer"]
        with patch.object(brief, "collect", return_value=request), patch.object(ledger, "me", return_value="reviewer"), \
                patch.dict(globals(), evidence=lambda *args: request):
            self.assertFalse(brief.can_reuse("owner/repo", 20, HEAD))
            self.assertIn("fresh review", self.next_actions([row(20, mergeable="CONFLICTING")], [20]))
            request["requestedReviewers"] = []
            self.assertTrue(brief.can_reuse("owner/repo", 20, HEAD))
            request["failedFetches"] = ["timeline"]
            self.assertFalse(brief.can_reuse("owner/repo", 20, HEAD))
            self.assertNotIn("settled", self.next_actions([row(20)], [20]))

    def test_old_round_cannot_settle_on_the_same_head_without_revalidation(self):
        self.save(adr_gated(20))
        self.round = ledger.round_start("main", "owner/repo")
        text = self.next_actions([row(20)], [20])
        self.assertIn("revalidate", text)
        self.assertNotIn("settled", text)

    def test_unrelated_wake_checks_hold_without_stalling_thirteen_reviews(self):
        import merge_hold
        numbers = list(range(17, 30))
        with patch.object(merge_hold, "sweep", return_value=["#42 merged during hold"]) as sweep:
            text = self.next_actions([row(n) for n in numbers], numbers)
            sweep.assert_called_once_with("owner/repo")
            self.assertIn("#42 merged during hold", text)
            self.assertEqual(text.count("review: no saved assessment"), len(numbers))
            self.save(*(assessment(n) for n in numbers))
            with patch.object(merge_hold, "active", return_value=True):
                text = self.next_actions([row(n) for n in numbers], numbers)
                self.assertIn("Round work on 0 of 13", text)
                self.assertNotIn("approve, then", text)

    def mixed_queue(self):
        self.save(assessment(17), assessment(18), assessment(19), adr_gated(20), assessment(21))
        return [row(16 + 6, head="e" * 40),  # #22 opened after the scope snapshot
                row(17, head="c" * 40), row(18, head="d" * 40), row(19, decision="APPROVED"), row(20),
                row(21, decision="APPROVED", auto=True, checks=PENDING)]

    def test_round_actions_and_waits_in_a_mixed_queue(self):
        text = self.next_actions(self.mixed_queue(), [16, 17, 18, 19, 20, 21],
                                 reviews={17: HEAD, 18: HEAD, 21: HEAD}, base_only={18})
        work, waiting = self.sections(text)
        self.assertIn("Round work on 3 of 6 scoped PR(s), run mode settle:", work)
        self.assertIn("#17     review at new head ccccccccc", work)
        self.assertIn("#18     reapprove: only clean base merges since the round's approval", work)
        self.assertIn("#19     sweep: approved with auto-merge off", work)
        self.assertNotIn("#20", work)
        self.assertNotIn("#21", work)
        self.assertIn("#20     owner decision adr:183 (Product owner); ask it with ledger.py waiting", self.yours(text))
        self.assertNotIn("#20", waiting)
        self.assertIn("#21     CI pending: 1 check(s); GitHub: auto-merge is on", waiting)
        self.assertIn("JOINED, outside this round until a new intake answer adds them: #22", text)
        self.assertIn("LEFT the queue: #16", text)
        self.assertNotIn("settled", text)

    def test_owner_decisions_split_between_you_and_someone_else_as_ledger_waiting_does(self):
        # Live: Seth's own decisions were listed under "Waiting on someone else". The user is `reviewer`.
        for_me, for_alex = adr_gated(30), adr_gated(31)
        for_me["decisions"][0].update(subject="adr:184", owner_login="reviewer")
        for_alex["decisions"][0].update(subject="adr:185", owner_login="alex")
        self.save(for_me, for_alex)
        text = self.next_actions([row(30), row(31)], [30, 31])
        _, waiting = self.sections(text)
        self.assertIn("#30     owner decision adr:184 (Product owner); ask it with ledger.py waiting", self.yours(text))
        self.assertNotIn("#31", self.yours(text))
        self.assertIn("#31     owner decision adr:185 (Product owner)", waiting)
        self.assertNotIn("#30", waiting)
        self.assertTrue(text.rstrip().endswith("settled: no scoped PR has an action left for the round"), text)

    def test_settled_when_only_others_have_work_and_an_answer_makes_work_again(self):
        rows = self.mixed_queue()
        text = self.next_actions(rows, [20, 21], reviews={21: HEAD})
        self.assertIn("Round work on 0 of 2 scoped PR(s)", text)
        self.assertTrue(text.rstrip().endswith("settled: no scoped PR has an action left for the round"), text)
        ledger.decide("adr:183", "accept", "Accept ADR 183", repo="owner/repo")
        text = self.next_actions(rows, [20, 21], reviews={21: HEAD})
        work, waiting = self.sections(text)
        self.assertIn("#20     decision answered: approve, then auto-merge", work)
        self.assertNotIn("#20", waiting)
        self.assertNotIn("settled", text)


    def test_a_bot_comment_at_the_head_over_its_older_changes_request_is_dismiss_bot(self):
        self.save(assessment(23))
        reviews = [{"id": 9, "state": "CHANGES_REQUESTED", "user": BOT, "submitted_at": "2026-11-11T19:00:00Z",
                    "commit_id": "c" * 40},
                   {"id": 10, "state": "COMMENTED", "user": BOT, "submitted_at": "2026-11-11T19:30:00Z", "commit_id": HEAD}]
        rows = [row(23, decision="CHANGES_REQUESTED")]
        work, _ = self.sections(self.next_actions(rows, [23], others={23: reviews},
                                                  policies={"dismiss-bot-review": "auto"}))
        self.assertIn("#23     dismiss-bot: review-bot[bot]'s changes request at ccccccccc still blocks", work)
        self.assertIn("findings.py 23 --draft 9", work)
        # Under the default ask, the round does not list the dismissal as its own work.
        work, waiting = self.sections(self.next_actions(rows, [23], others={23: reviews}))
        self.assertNotIn("dismiss-bot:", work)
        self.assertIn("dismissing it needs the dismiss-bot-review policy", waiting)
        # A changes request at the head is a live verdict, not a stale one.
        live = [{**reviews[0], "commit_id": HEAD}, reviews[1]]
        text = self.next_actions(rows, [23], others={23: live}, policies={"dismiss-bot-review": "auto"})
        self.assertNotIn("dismiss", text)

    def test_behind_a_merge_queue_base_is_not_an_update_branch(self):
        # Live #3811: BEHIND on a base with strict checks and a required merge queue listed update-branch.
        self.save(assessment(26))
        rows = [row(26, mergeStateStatus="BEHIND", baseRefName="main")]
        strict = {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": True}}
        work, waiting = self.sections(self.next_actions(rows, [26], level="moderate",
                                                        rules=[strict, {"type": "merge_queue"}]))
        self.assertNotIn("update-branch", work)
        self.assertIn("#26     land: approve, then auto-merge", work)
        self.assertNotIn("behind base", waiting)
        work, _ = self.sections(self.next_actions(rows, [26], level="moderate", rules=[strict]))
        self.assertIn("#26     update the branch: branch_write.py update-branch", work)
        self.assertNotIn("land:", work)
        # Live #3979: under a last-push rule the round's own base merge would block its approval, so the author merges.
        last_push = {"type": "pull_request", "parameters": {"require_last_push_approval": True}}
        work, waiting = self.sections(self.next_actions(rows, [26], level="moderate", rules=[strict, last_push]))
        self.assertNotIn("update-branch", work)
        self.assertIn("behind base; merge it yourself", waiting)

    def test_the_sweep_skips_a_pr_already_in_the_merge_queue(self):
        self.save(assessment(24), assessment(25))
        rows = [row(24, decision="APPROVED", node="PR_24"), row(25, decision="APPROVED", node="PR_25")]
        work, waiting = self.sections(self.next_actions(rows, [24, 25], queued={"PR_24"}))
        self.assertNotIn("#24", work)
        self.assertIn("#24     GitHub: in the merge queue", waiting)
        self.assertIn("#25     sweep: approved with auto-merge off", work)

    def test_the_same_state_twice_prints_unchanged(self):
        self.save(assessment(19))
        rows = [row(19, decision="APPROVED")]
        first = self.next_actions(rows, [19])
        self.assertIn("#19     sweep", first)
        second = self.next_actions(rows, [19])
        self.assertEqual(second.strip(), "unchanged: the work list matches the last one")

    def test_a_check_that_failed_before_the_base_changed_is_stale_not_red(self):
        # Live #3663: "select" in "Build preview pair" failed before GitHub retargeted the PR.
        self.save(assessment(26))
        failed = {"name": "select", "workflowName": "Build preview pair", "conclusion": "FAILURE",
                  "startedAt": "2026-11-11T19:00:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/77/job/1"}
        moved = [{"event": "base_ref_changed", "created_at": "2026-11-11T19:10:00Z"}]
        text = self.next_actions([row(26, checks=[failed])], [26], timeline={26: moved})
        self.assertIn("stale check: select (Build preview pair) ran for an event from before the base changed", text)
        self.assertIn("a new push or closing and reopening the PR", text)
        self.assertNotIn("gh run rerun", text)
        self.assertNotIn("author: red CI", text)
        # The same failure after the base change is red CI.
        rerun = {**failed, "startedAt": "2026-11-11T19:20:00Z"}
        runs = {"77": {"created_at": "2026-11-11T19:20:00Z", "run_started_at": "2026-11-11T19:20:00Z"}}
        text = self.next_actions([row(26, checks=[rerun])], [26], timeline={26: moved}, runs=runs)
        self.assertIn("author: red CI", text)

    def test_a_rerun_after_the_base_changed_of_a_run_from_before_it_is_stale(self):
        # Live #3663: attempt 2 of "select" started after the retarget but replayed the 11-25 pull_request event.
        self.save(assessment(26))
        rerun = {"name": "select", "workflowName": "Build preview pair", "conclusion": "FAILURE",
                 "startedAt": "2026-11-26T16:56:00Z", "detailsUrl": "https://github.com/o/r/actions/runs/77/job/2"}
        moved = [{"event": "base_ref_changed", "created_at": "2026-11-26T14:27:00Z"}]
        runs = {"77": {"created_at": "2026-11-25T10:00:00Z", "run_started_at": "2026-11-26T16:56:00Z",
                       "run_attempt": 2}}
        text = self.next_actions([row(26, checks=[rerun])], [26], timeline={26: moved}, runs=runs)
        self.assertIn("stale check: select (Build preview pair) ran for an event from before the base changed", text)
        self.assertNotIn("author: red CI", text)


    REMOVED = [{"event": "added_to_merge_queue", "created_at": "2026-11-11T19:00:00Z"},
               {"event": "removed_from_merge_queue", "created_at": "2026-11-11T19:20:00Z"}]

    def test_a_pr_the_merge_queue_removed_is_a_flake_requeue_not_a_sweep(self):
        self.save(assessment(27))
        rows = [row(27, decision="APPROVED", node="PR_27")]
        removal = dict(timeline={27: self.REMOVED}, removed={"PR_27": "failed_checks"},
                       policies={"requeue-flake": "auto"})
        work, _ = self.sections(self.next_actions(rows, [27], **removal))
        self.assertIn("#27     requeue-flake: removed from the merge queue", work)
        self.assertNotIn("sweep", work)
        ledger.record_write("owner/repo", 27, "requeue", HEAD)
        work, waiting = self.sections(self.next_actions(rows, [27], **removal))
        self.assertNotIn("#27", work)
        self.assertIn("removed from the merge queue again after the round's one flake requeue", waiting)

    def test_only_a_removal_for_failed_checks_is_offered_a_flake_requeue(self):
        # Live #3828 (manual) and #3827 (merge_conflict): --next offered requeue-flake for every removal.
        self.save(assessment(28))
        rows = [row(28, decision="APPROVED", node="PR_28")]
        for reason in ("manual", "merge_conflict"):
            work, waiting = self.sections(self.next_actions(rows, [28], timeline={28: self.REMOVED},
                                                            removed={"PR_28": reason}, policies={"requeue-flake": "auto"}))
            self.assertNotIn("#28", work)
            self.assertIn(f"#28     owner: removed from the merge queue ({reason}), not for failed checks", waiting)

    def test_a_pr_someone_put_back_in_the_merge_queue_has_nothing_to_requeue(self):
        # Live #3818: Seth had re-added it, and the round still treated it as a removal.
        self.save(assessment(31))
        rows = [row(31, decision="APPROVED", node="PR_31")]
        work, waiting = self.sections(self.next_actions(rows, [31], timeline={31: self.REMOVED},
                                                        removed={"PR_31": ["failed_checks", "added"]},
                                                        policies={"requeue-flake": "auto"}))
        self.assertNotIn("#31", work)
        self.assertIn("#31     GitHub: in the merge queue", waiting)

    def test_a_new_head_after_a_merge_conflict_removal_is_handled_like_any_head(self):
        # Live #3810: the queue removed it for a merge conflict, the author pushed a new head and the round
        # approved it there; --next then held it as a removal for a person to requeue.
        self.save(assessment(32))
        rows = [row(32, decision="APPROVED", node="PR_32")]
        work, waiting = self.sections(self.next_actions(rows, [32], reviews={32: HEAD}, timeline={32: self.REMOVED},
                                                        removed={"PR_32": ["merge_conflict", "pushed"]}))
        self.assertIn("#32     sweep: approved with auto-merge off", work)
        self.assertNotIn("removed from the merge queue", waiting)

    def test_an_approval_dismissed_because_the_merge_base_moved_waits_on_the_author(self):
        # Live #3828: GitHub dismissed the round's approval three times at an unchanged head, and --next kept
        # offering the approval and a carry, which GitHub dismissed again until the author merged the base.
        moved = "The merge-base changed after approval."
        cases = [(33, {}, moved, False), (34, {}, "Outdated after the rebase discussion.", True),
                 (35, {"updatedAt": "2026-11-12T08:05:00Z"}, moved, False),
                 (36, {"updatedAt": "2026-11-12T08:05:00Z"}, "Outdated after the rebase discussion.", True)]
        for n, changes, message, offered in cases:
            with self.subTest(changes=changes, message=message):
                self.save(assessment(n))
                dismissed = [{"id": 7, "state": "DISMISSED", "user": {"login": "reviewer"},
                              "submitted_at": "2026-11-12T08:00:00Z", "commit_id": HEAD}]
                event = {"event": "review_dismissed", "created_at": "2026-11-12T08:05:00Z",
                         "actor": {"login": "author", "type": "User"},
                         "dismissed_review": {"review_id": 7, "state": "approved", "dismissal_message": message}}
                work, waiting = self.sections(self.next_actions(
                    [row(n, **changes)], [n], others={n: dismissed}, timeline={n: [event]}, forge={"timeline": [event]}))
                self.assertEqual(f"#{n}" in work, offered, work)
                self.assertEqual(f"#{n}     author: merge the base; GitHub dismisses approvals while the merge "
                                 "base moves" in waiting, not offered, waiting)

    def test_your_own_pr_in_the_merge_queue_is_not_listed_to_land(self):
        # Live #3820 and #3822: the user's own PRs already in the merge queue were listed as "land your own PR".
        self.save(assessment(29))
        rows = [row(29, node="PR_29", author={"login": "reviewer"})]
        own = {"own-pr-landing": "auto"}
        work, waiting = self.sections(self.next_actions(rows, [29], queued={"PR_29"}, policies=own))
        self.assertNotIn("#29", work)
        self.assertIn("#29     GitHub: in the merge queue", waiting)
        work, _ = self.sections(self.next_actions(rows, [29], policies=own))
        self.assertIn("#29     land your own PR", work)

    def test_an_approval_the_round_owes_is_listed_when_the_author_turned_auto_merge_on(self):
        # Live #3382 and #3663: auto-merge on hid the approval the round owed, so --next never listed it.
        self.save(assessment(40))
        rows = [row(40, auto=True)]
        work, _ = self.sections(self.next_actions(rows, [40]))
        self.assertIn("#40     land: approve, then auto-merge", work)
        # Once the round approved at the head, nothing is owed and GitHub decides.
        work, waiting = self.sections(self.next_actions(rows, [40], reviews={40: HEAD}))
        self.assertNotIn("#40", work)
        self.assertIn("#40     GitHub: auto-merge is on", waiting)

    def queued_after_base_move(self, number, queued):
        """An approved PR at the reviewed head whose base moved, with GitHub's mergeability UNKNOWN throughout."""
        self.save(assessment(number))
        rows = [row(number, decision="APPROVED", node=f"PR_{number}", baseRefOid="c" * 40, mergeable="UNKNOWN",
                    mergeStateStatus="UNKNOWN")]
        forge = {"/files": [{"filename": "src/app.py"}],
                 "compare": {"status": "ahead", "files": [{"filename": "docs/other.md"}]},
                 f"pulls/{number}": {"head": {"sha": HEAD}, "mergeable": None}}
        return self.next_actions(rows, [number], reviews={number: HEAD}, forge=forge, target="c" * 40,
                                 queued={f"PR_{number}"} if queued else ())

    def test_a_queued_pr_whose_base_moved_settles_without_waiting_on_mergeability(self):
        # Live #3663 and #3735: GitHub reports mergeability UNKNOWN for a PR in the merge queue, so the round
        # listed "review again" on every wake and never settled; the 2 s/4 s retry read UNKNOWN again.
        text = self.queued_after_base_move(41, queued=True)
        work, waiting = self.sections(text)
        self.assertNotIn("#41", work)
        self.assertIn("#41     GitHub: in the merge queue", waiting)
        self.assertTrue(text.rstrip().endswith("settled: no scoped PR has an action left for the round"), text)
        self.assertEqual(self.slept.call_count, 0)
        # Outside the queue, unknown mergeability is still read again and then holds.
        work, _ = self.sections(self.queued_after_base_move(42, queued=False))
        self.assertIn("#42     review again: base moved and GitHub has not reported the PR mergeable", work)
        self.assertEqual(self.slept.call_count, len(freshness.MERGEABLE_WAITS))

    def test_carry_is_suggested_only_for_a_move_carry_accepts(self):
        # Live #3382 (base overlap) and #3745 (conflict): --next offered a carry the carry always refuses.
        self.save(assessment(43))
        forge = {"/files": [{"filename": "src/app.py"}],
                 "compare": {"status": "ahead", "files": [{"filename": "src/app.py"}]},
                 "timeline": [{"event": "commented", "created_at": "2026-11-12T08:00:00Z",
                               "user": {"login": "alex", "type": "User"}}]}
        moved = dict(baseRefOid="c" * 40)
        for changes, reason in ((moved, "base changed files this PR changes: src/app.py"),
                                ({**moved, "mergeable": "CONFLICTING"}, "GitHub reports the PR conflicting")):
            work, _ = self.sections(self.next_actions([row(43, **changes)], [43], forge=forge, target="c" * 40))
            self.assertIn(f"#43     review again: {reason}", work)
            self.assertNotIn("--carry", work)
        # A person's comment is a move carry accepts once the round has read it.
        work, _ = self.sections(self.next_actions([row(43, updatedAt="2026-11-12T08:05:00Z")], [43], forge=forge))
        self.assertIn("#43     review again: commented by alex since the assessment", work)
        self.assertIn('reapprove.py 43 --carry --read "<why>"', work)


if __name__ == "__main__":
    unittest.main()
