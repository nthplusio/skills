"""When a check is advised to run, wait or be skipped, that the advice never blocks one,
and which passes let waiting work start.

Run with python3 -B -m unittest discover -s <this directory>.
"""

import json
import subprocess

import test_operations
from test_acceptance import GoalRuns
from test_quality import Quality
from test_run import DEFECT, PASS, Repository, Workspace, task

CHECKED = "## Verification\nunit-test-verified\n"


class Advice(Workspace):
    settings = {"limits": {"concurrent": 9}}

    def advice(self, name):
        found = {item["check"]: item for item in self.ok("next")["verification"]}
        return found[name]["advice"], found[name]["waitsFor"]

    def land(self, *names):
        for name in names:
            self.dispatch(name)
            self.finish(name)

    def checkout(self, *extra, **risk):
        """Two changes to one feature, a check of the first, and unrelated work."""
        self.start(task("cart", group="checkout", **risk), task("total", group="checkout"), task("docs"),
                   task("check-cart", "verifier", verifies="cart"), *extra)

    def test_a_check_waits_for_related_work_and_never_for_unrelated_work(self):
        self.checkout()
        self.land("cart")
        self.dispatch("docs")
        self.dispatch("total")
        found = self.ok("next")
        self.assertEqual(self.advice("check-cart"), ("wait", ["total"]))
        self.assertEqual((found["launchable"], found["heldChecks"]), (["check-cart"], ["check-cart"]))
        self.assertNotIn("launch", [a["type"] for a in found["actions"]])
        self.assertIn("Leave check-cart for now", " ".join(found["doNow"]))
        self.finish("total")
        self.assertEqual(self.advice("check-cart"), ("run", []))
        self.assertIn("launch", [a["type"] for a in self.ok("next")["actions"]])

    def test_the_lead_can_run_a_check_the_advice_would_hold(self):
        self.checkout()
        self.land("cart")
        self.dispatch("total")
        reserved = self.ok("reserve", "--task", "check-cart")
        self.assertIn("the advice is to wait", " ".join(reserved["warnings"]))
        self.dispatch("check-cart")
        self.finish("check-cart", CHECKED)
        self.assertEqual(self.ok("next")["toIntegrate"], ["cart"])

    def test_a_mistake_that_is_hard_to_undo_is_checked_at_once(self):
        self.checkout(hardToUndo=True)
        self.land("cart")
        self.dispatch("total")
        self.assertEqual(self.advice("check-cart")[0], "run")

    def test_a_check_runs_when_the_next_task_needs_only_its_answer(self):
        self.checkout(task("receipt", dependsOn=["cart"]))
        self.land("cart")
        self.dispatch("total")
        self.assertEqual(self.advice("check-cart")[0], "run")

    def test_a_check_does_not_wait_for_work_that_waits_for_another_check(self):
        self.start(task("cart", group="checkout"), task("total", group="checkout"),
                   task("receipt", group="checkout", dependsOn=["cart", "total"]),
                   task("check-cart", "verifier", verifies="cart"), task("check-total", "verifier", verifies="total"))
        self.land("cart", "total")
        self.assertEqual([self.advice(n)[0] for n in ("check-cart", "check-total")], ["run", "run"])

    def test_a_check_does_not_wait_for_related_work_someone_outside_holds(self):
        self.start(task("cart", group="checkout"), task("check-cart", "verifier", verifies="cart"),
                   task("total", group="checkout", hold={"party": "bank", "release": "sends the rates"}))
        self.land("cart")
        self.assertEqual(self.advice("check-cart")[0], "run")

    def test_the_fifth_unchecked_change_ends_the_wait(self):
        names = [f"part-{n}" for n in range(1, 7)]
        self.start(*(task(n, group="checkout") for n in names), task("check-one", "verifier", verifies="part-1"))
        self.land(*names[:4])
        self.assertEqual(self.advice("check-one"), ("wait", names[4:]))
        self.land(names[4])
        self.assertEqual(self.advice("check-one")[0], "run")

    def test_a_second_check_of_the_group_waits_for_the_running_one(self):
        self.start(task("cart", group="checkout"), task("total", group="checkout"), task("docs"),
                   *(task(f"check-{n}", "verifier", verifies=n) for n in ("cart", "total", "docs")))
        self.land("cart", "total", "docs")
        self.dispatch("check-cart")
        self.assertEqual(self.advice("check-total"), ("wait", ["check-cart"]))
        self.assertEqual(self.advice("check-docs"), ("run", []))

    def test_related_work_takes_the_last_slot_before_a_check_that_should_wait(self):
        self.settings = {"limits": {"concurrent": 1}}
        self.setUp()
        self.start(task("cart", group="checkout"), task("check-cart", "verifier", verifies="cart"),
                   task("total", group="checkout"))
        self.land("cart")
        self.assertEqual(self.ok("next")["launchable"], ["total"])

    def test_separate_checks_of_one_group_are_named_in_the_plan_unless_one_is_hard_to_undo(self):
        checks = [task(f"check-{n}", "verifier", verifies=n) for n in ("cart", "total")]
        self.plan(task("cart", group="checkout"), task("total", group="checkout"), *checks)
        self.assertIn("group checkout has separate checks", " ".join(self.ok("check")["warnings"]))
        self.plan(task("cart", group="checkout", hardToUndo=True), task("total", group="checkout"), *checks)
        self.assertNotIn("separate checks", " ".join(self.ok("check")["warnings"]))
        self.plan(task("cart"), task("check", "verifier", verifies="cart", group="checkout"))
        self.assertIn("set group on the work", self.refused("check"))

    def ungrouped(self, out):
        return [w for w in out["warnings"] if "have no group" in w]

    def test_a_check_of_several_ungrouped_tasks_is_named_until_they_share_a_group_or_pass(self):
        def stage(**extra):
            return [task("cart", **extra), task("total", **extra), task("docs"),
                    task("check-stage", "verifier", verifies="cart", dependsOn=["cart", "total"]),
                    task("final", "verifier", dependsOn=["cart", "total", "docs"])]
        self.plan(*stage(group="checkout"))
        self.assertEqual(self.ungrouped(self.ok("check")), [])
        self.plan(*({k: v for k, v in t.items() if k != "verifies"} for t in stage()))
        self.assertIn("check-stage covers cart, total", self.ungrouped(self.ok("check"))[0])
        self.start(*stage())
        found = self.ungrouped(self.ok("check"))
        # The final check joins unrelated work on purpose, so only the narrower one is named.
        self.assertEqual(len(found), 1)
        self.assertIn("check-stage covers cart, total, which have no group", found[0])
        self.assertIn("check-stage covers cart, total, which have no group", " ".join(self.ok("next")["doNow"]))
        self.land("cart", "total")
        self.assertEqual(self.ungrouped(self.ok("check")), [])
        self.assertNotIn("no group", " ".join(self.ok("next")["doNow"]))

    def test_a_failed_check_is_named_again_when_its_fixes_have_no_group(self):
        stage = [task("cart"), task("total"), task("check-stage", "verifier", verifies="cart", dependsOn=["total"])]
        self.start(*stage)
        self.land("cart", "total")
        self.dispatch("check-stage")
        self.finish("check-stage", "## Verification\nverifier-failed\n")
        stage[2]["dependsOn"] += ["fix-tax", "fix-count"]
        self.plan(*stage, task("fix-tax"), task("fix-count"))
        self.assertIn("fix-tax, fix-count", self.ungrouped(self.ok("sync"))[0])

    def test_only_the_work_a_check_covers_decides_which_check_is_the_whole_runs(self):
        work = [task("cart"), task("total"), task("docs")]
        early = task("check-early", "verifier", verifies="docs")
        final = task("final", "verifier", dependsOn=["cart", "total", "docs"])
        self.plan(*work, early, task("check-stage", "verifier", dependsOn=["cart", "total", "check-early"]), final)
        self.assertEqual([w.split()[0] for w in self.ungrouped(self.ok("check"))], ["check-stage"])
        self.plan(*work, early, final, task("spike"),
                  task("old-final", "verifier", dependsOn=["cart", "total", "docs", "spike"], supersededBy=["final"]))
        self.assertEqual(self.ungrouped(self.ok("check")), [])

    def test_a_check_waits_for_work_related_to_anything_it_depends_on(self):
        self.start(task("cart"), task("total", group="checkout"), task("receipt", group="checkout"),
                   task("check-stage", "verifier", verifies="cart", dependsOn=["total"]))
        self.land("cart", "total")
        self.dispatch("receipt")
        self.assertEqual(self.advice("check-stage"), ("wait", ["receipt"]))
        self.finish("receipt")
        self.assertEqual(self.advice("check-stage"), ("run", []))

    def test_work_a_passed_check_depended_on_no_longer_counts_as_unchecked(self):
        names = [f"part-{n}" for n in range(1, 9)]
        self.start(*(task(n, group="checkout") for n in names),
                   task("check-early", "verifier", verifies="part-1", dependsOn=["part-2"]),
                   task("check-late", "verifier", verifies="part-3"))
        self.land(*names[:2])
        self.dispatch("check-early")
        self.finish("check-early", CHECKED)
        self.land(*names[2:6])
        self.assertEqual(self.advice("check-late"), ("wait", names[6:]))
        self.land(names[6])
        self.assertEqual(self.advice("check-late")[0], "run")


class WaitingWork(Workspace):
    """A task that waits on a check starts only on a pass that covers the latest version of all the check lists."""
    settings = {"limits": {"concurrent": 9}, "retry": {"rounds": 1}}

    def do(self, *names):
        for name in names:
            self.dispatch(name)
            self.finish(name, CHECKED if self.row(name)["type"] == "verifier" else PASS)

    def work(self, name, **keys):
        return task(name, pathsAllowed=[], **keys)

    def replan(self, *tasks):
        self.plan(*tasks)
        self.ok("sync")

    def rework(self, name, check):
        """Another check of the task fails it, and it is done again."""
        self.dispatch(check)
        self.finish(check, CHECKED.replace("unit-test-verified", "verifier-failed"))
        self.do(name)

    def assert_held_until(self, check):
        found = self.ok("next")
        self.assertNotIn("later", found["launchable"])
        self.assertEqual(found["waiting"]["later"], [check])
        self.assertIn(check, found["launchable"])  # never a dead end: the check that frees it is on offer
        self.refused("reserve", "--task", "later")
        self.do(check)
        self.assertIn("later", self.ok("next")["launchable"])

    def test_work_added_to_a_passed_check_holds_what_waits_on_it(self):
        for kind in ({"dependsOn": ["a"]}, {"verifies": "a"}):
            with self.subTest(**kind):
                self.setUp()
                self.start(self.work("a"), task("check", "verifier", **kind), self.work("later", dependsOn=["check"]))
                self.do("a", "check")
                self.assertIn("later", self.ok("next")["launchable"])
                for added in (["b"], ["b", "c"], ["b", "c", "d"]):  # each round is new input, not another failure
                    listed = {**kind, "dependsOn": [*kind.get("dependsOn", []), *added]}
                    self.replan(self.work("a"), *map(self.work, added), task("check", "verifier", **listed),
                                self.work("later", dependsOn=["check"]))
                    self.assertNotIn("later", self.ok("next")["launchable"])
                    self.do(added[-1])
                    self.assert_held_until("check")

    def test_rework_holds_what_waits_on_a_check_or_on_the_check_that_replaced_it(self):
        for waits_on in ("check", "old"):
            with self.subTest(waits_on=waits_on):
                self.setUp()
                self.start(self.work("a"), task("check", "verifier", verifies="a"), task("audit", "verifier", verifies="a"),
                           task("old", "verifier", verifies="a", supersededBy=["check"]),
                           self.work("later", dependsOn=[waits_on]))
                self.do("a", "check")
                self.assertIn("later", self.ok("next")["launchable"])
                self.rework("a", "audit")
                self.assert_held_until("check")

    def test_a_check_that_lists_only_checks_answers_for_the_work_under_them(self):
        self.start(self.work("a"), task("inner", "verifier", verifies="a"), task("audit", "verifier", verifies="a"),
                   task("check", "verifier", dependsOn=["inner"]), self.work("later", dependsOn=["check"]))
        self.do("a", "inner", "check")
        self.assertIn("later", self.ok("next")["launchable"])
        self.rework("a", "audit")
        self.assertNotIn("later", self.ok("next")["launchable"])
        self.do("inner")
        self.assert_held_until("check")

    def test_unrelated_work_never_holds_what_waits_on_a_check(self):
        for waits_on in ("check", "old"):
            with self.subTest(waits_on=waits_on):
                self.setUp()
                self.start(self.work("a"), self.work("other"), task("check", "verifier", dependsOn=["a"]),
                           task("old", "verifier", dependsOn=["a"], supersededBy=["check"]),
                           self.work("later", dependsOn=[waits_on]))
                self.do("a", "check", "other")
                found = self.ok("next")
                self.assertEqual([item["task"] for item in found["retry"]], ["check"])
                self.assertIn("later", found["launchable"])


class PassedChecks(Repository):
    """A check of merged work whose pass the recorder withdrew after more work landed."""
    settings = {"limits": {"concurrent": 9}}

    def merge(self, name, path):
        self.dispatch(name)
        self.write(path, f"{name}\n")
        commit = self.commit(name)
        self.finish(name, PASS.replace("`feature/actual`", f"`main` at {commit}"))
        self.integrate(name, "--in-place")
        return commit

    def pass_group(self, *extra):
        self.start(task("a", group="cart"), task("b"), *extra,
                   task("check-cart", "verifier", dependsOn=["a"]), task("final", "verifier", dependsOn=["a", "b"]))
        head = self.merge("a", "packages/a/keep.py")
        self.ok("dispatch", "--task", "check-cart", "--handle-id", "T-check-cart", "--brief",
                self.brief("check-cart", text="## Status\n## Branch\n## Verification\n## Target\n{task} {writer} " + head))
        self.finish("check-cart", CHECKED + f"## Target\n`main` at {head}\n")

    def advice(self):
        return next(i for i in self.ok("next")["verification"] if i["check"] == "check-cart")

    def test_a_pass_that_only_unrelated_work_disturbed_is_left_to_the_final_check(self):
        self.pass_group()
        self.merge("b", "packages/b/keep.py")
        self.assertEqual(self.advice()["advice"], "reuse")
        steps = [step for step in self.ok("next")["doNow"] if "check-cart" in step]
        self.assertTrue(steps)
        self.assertTrue(all("Set supersededBy" in step for step in steps), steps)
        # The lead may run it anyway, so the step keeps what dispatch will demand.
        self.assertIn("dispatch refuses a brief that does not name it", steps[0])
        self.assertIn("--model ", steps[0])
        plan = json.loads((self.workspace / "plan.json").read_text())
        next(t for t in plan["tasks"] if t["name"] == "check-cart")["supersededBy"] = ["final"]
        (self.workspace / "plan.json").write_text(json.dumps(plan))
        self.ok("sync")
        self.assertEqual(self.ok("next")["launchable"], ["final"])

    def test_only_the_final_check_can_stand_in_for_a_group_check(self):
        self.pass_group(task("c"), task("audit", "verifier", verifies="c", dependsOn=["a"]))
        self.merge("b", "packages/b/keep.py")
        self.assertEqual(self.advice()["advice"], "reuse")
        self.assertIn("final checks the whole later", self.advice()["reason"])

    def test_a_change_inside_the_group_or_in_a_file_nobody_owns_needs_the_check_again(self):
        for path in ("packages/a/keep.py", "packages/shared.lock"):
            with self.subTest(path=path):
                self.setUp()
                self.pass_group()
                self.write(path, "edited by the lead\n")
                self.commit("edit")
                self.assertEqual(self.advice()["advice"], "run")


class GroupCandidates(Quality):
    """A group merged on its own branch, which lacks unrelated work already on main."""

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, check=True, env=self.env, capture_output=True,
                              text=True).stdout.strip()

    def merge(self, name, branch):
        self.git("switch", "-q", branch)
        base = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", f"work-{name}")
        (self.root / f"packages/{name}").mkdir(parents=True)
        (self.root / f"packages/{name}/new.py").write_text("new\n")
        self.commit(name)
        self.git("switch", "-q", branch)
        self.git("merge", "-q", "--no-ff", "-m", f"merge {name}", f"work-{name}")
        self.dispatch(name, "--brief", self.brief_file(name), "--start-commit", base)
        self.finish(name, PASS.replace("feature/actual", f"work-{name}"))
        return self.ok("integrate", "--task", name, "--commit", "HEAD", "--ref", f"work-{name}")["integration"]["commit"]

    def begin(self, *finals):
        (self.root / ".git/info/exclude").write_text("handoff.md\n.nthplusio-skills/\n")
        self.start(task("parked", pathsAllowed=["packages/parked/**", "packages/shared.py"]),
                   task("cart", group="checkout"), task("total", group="checkout"), *finals,
                   task("check-checkout", "verifier", dependsOn=["cart", "total"]))
        self.q_ok("freeze")
        self.git("branch", "trial")
        self.merge("parked", "main")
        self.merge("cart", "trial")
        merged = self.merge("total", "trial")
        self.git("switch", "-q", "main")
        return merged

    def test_a_group_check_reads_its_own_branch_and_leaves_other_work_to_the_final_check(self):
        merged = self.begin(task("final", "verifier", dependsOn=["parked", "cart", "total"]))
        # The checkout is on main, which lacks the group.
        self.assertIn("cart, total", self.q_refused("brief", "--task", "check-checkout"))
        brief = self.brief_file("check-checkout", "--candidate-ref", "trial")
        self.assertIn(f"Check the integrated candidate `{merged}`", brief.read_text())
        sent = self.dispatch("check-checkout", "--brief", brief)
        self.assertEqual(sent["candidate"], merged)
        self.finish("check-checkout", CHECKED + f"## Target\n`trial` at {merged}\n")
        self.assertEqual(self.row("check-checkout")["resultStatus"], "success")
        # The group's pass never stands in for the check of the whole.
        self.assertIn("the final check final has not passed", self.ok("next")["acceptance"]["blockers"])
        self.assertIn("does not contain", self.q_refused("brief", "--task", "final", "--candidate-ref", "trial"))
        self.git("merge", "-q", "--no-ff", "-m", "merge the group", "trial")
        whole = self.git("rev-parse", "HEAD")
        self.launch("final")
        self.finish("final", CHECKED + f"## Target\n`main` at {whole}\n")
        accepted = self.ok("next")["acceptance"]
        self.assertEqual((accepted["blockers"], accepted["candidate"]["commit"]), ([], whole))

    def pass_group(self, *finals):
        merged = self.begin(*finals)
        self.dispatch("check-checkout", "--brief", self.brief_file("check-checkout", "--candidate-ref", "trial"))
        self.finish("check-checkout", CHECKED + f"## Target\n`trial` at {merged}\n")

    def replan(self, change):
        path = self.workspace / "plan.json"
        plan = json.loads(path.read_text())
        change(plan["tasks"])
        path.write_text(json.dumps(plan))
        self.ok("sync")

    def test_a_group_pass_stops_counting_when_no_wider_check_covers_the_rest(self):
        self.pass_group(task("final", "verifier", dependsOn=["parked", "cart", "total"]))
        self.assertEqual(self.ok("next")["retry"], [])
        self.replan(lambda tasks: tasks.remove(next(t for t in tasks if t["name"] == "final")))
        found = self.ok("next")
        self.assertEqual(found["acceptance"]["state"], "not-accepted")
        self.assertIn("parked", " ".join(found["acceptance"]["blockers"]))

    def test_edits_in_a_checkout_the_group_check_did_not_read_leave_its_pass_alone(self):
        self.pass_group(task("final", "verifier", dependsOn=["parked", "cart", "total"]))
        (self.root / "packages/parked/new.py").write_text("edited on main\n")
        self.assertEqual(self.ok("next")["retry"], [])
        self.git("restore", ".")
        self.git("switch", "-q", "trial")
        self.assertEqual(self.ok("next")["retry"], [])
        (self.root / "packages/cart/new.py").write_text("edited on the group's branch\n")
        self.assertIn("check-checkout", str(self.ok("next")["retry"]))

    def test_edits_made_before_a_group_check_was_sent_do_not_count_as_later_ones(self):
        final = task("final", "verifier", dependsOn=["parked", "cart", "total"])
        # The edit sits in a file both branches hold alike, so it follows the checkout between them.
        for sent_from, other in (("trial", "main"), ("main", "trial")):
            for afterwards in ("kept", "undone"):
                with self.subTest(sent_from=sent_from, afterwards=afterwards):
                    self.setUp()
                    edited = self.root / "packages/shared.py"
                    edited.parent.mkdir(exist_ok=True)
                    edited.write_text("shared\n")
                    self.commit("a shared file")
                    merged = self.begin(final)
                    self.git("switch", "-q", sent_from)
                    edited.write_text("edited before the check\n")
                    self.dispatch("check-checkout", "--brief",
                                  self.brief_file("check-checkout", "--candidate-ref", "trial"))
                    self.finish("check-checkout", CHECKED + f"## Target\n`trial` at {merged}\n")
                    self.assertEqual(self.ok("next")["retry"], [])
                    if afterwards == "undone":
                        self.git("restore", ".")
                    self.git("switch", "-q", other)
                    self.assertEqual(self.ok("next")["retry"], [])
                    self.git("switch", "-q", "trial")
                    edited.write_text("edited after the check\n")
                    self.assertIn("check-checkout", str(self.ok("next")["retry"]))

    def test_a_wider_check_covers_replaced_work_through_its_replacement(self):
        self.begin(task("final", "verifier", dependsOn=["parked", "cart", "total"]))
        def replace(tasks):
            next(t for t in tasks if t["name"] == "parked")["supersededBy"] = ["parked-again"]
            tasks.append(task("parked-again", pathsAllowed=["packages/parked/**"], acceptance=["It loads"]))
        self.replan(replace)
        self.q_ok("freeze")
        self.brief_file("check-checkout", "--candidate-ref", "trial")
        said = self.q_refused("brief", "--task", "final", "--candidate-ref", "trial")
        self.assertIn("parked", said)

    def test_work_that_no_wider_check_covers_still_blocks_a_group_check(self):
        for finals in ((), (task("check-parked", "verifier", dependsOn=["parked"]),)):
            with self.subTest(finals=[t["name"] for t in finals]):
                self.setUp()
                self.begin(*finals)
                said = self.q_refused("brief", "--task", "check-checkout", "--candidate-ref", "trial")
                self.assertIn("parked", said)
                self.assertIn("final check", said)

    def test_only_a_final_check_takes_a_candidate(self):
        self.start(task("a"), task("look", "verifier", verifies="a"))
        self.q_ok("freeze")
        self.assertIn("no verifies", self.q_refused("brief", "--task", "look", "--candidate-ref", "main"))


class KnownFailures(Quality):
    def advice(self, name):
        return next(i for i in self.ok("next")["verification"] if i["check"] == name)

    def report(self, *reports):
        """A check of a that reports these defects."""
        self.launch("look")
        self.finish("look", f"## Verification\nunit-test-verified\nFindings: {json.dumps(list(reports))}\n")

    def test_a_check_is_not_offered_while_a_known_failure_still_needs_triage(self):
        self.start(task("a"), task("look", "verifier", verifies="a"), task("again", "verifier", verifies="a"))
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a")
        self.report(DEFECT)
        found = self.ok("next")
        self.assertEqual((found["launchable"], found["heldChecks"]), (["again"], ["again"]))
        self.assertNotIn("Launch again", " ".join(found["doNow"]))

    def test_a_check_waits_for_every_fix_on_its_way(self):
        self.start(task("a"), task("fix", pathsAllowed=["packages/a/**"], acceptance=["Two rows"]),
                   task("look", "verifier", verifies="a"), task("again", "verifier", verifies="a"))
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a")
        self.report(DEFECT, {**DEFECT, "id": "second"})
        self.q_ok("triage", "--finding", "look@1:second", "--disposition", "fix", "--task", "fix")
        self.assertEqual(self.advice("again")["waitsFor"], ["fix"])

    def test_other_work_that_lands_does_not_count_as_the_fix(self):
        (self.root / ".git/info/exclude").write_text("handoff.md\n")
        self.start(task("a"), task("b"), task("look", "verifier", verifies="a"),
                   task("both", "verifier", dependsOn=["a", "b"]))
        self.q_ok("freeze")
        self.launch("a")
        self.finish("a")
        self.report(DEFECT)
        self.integrate("a")
        self.launch("b")
        self.finish("b")
        self.integrate("b")
        self.assertEqual(self.advice("both")["advice"], "wait")

    def test_a_check_waits_for_the_fix_of_a_known_failure_and_runs_once_it_lands(self):
        self.start(task("a"), task("b"), task("fix", pathsAllowed=["packages/a/**"], acceptance=["Two rows"]),
                   task("look", "verifier", verifies="a"), task("again", "verifier", verifies="a"),
                   task("check-b", "verifier", verifies="b"))
        self.q_ok("freeze")
        for name in ("a", "b"):
            self.launch(name)
            self.finish(name)
        self.launch("look")
        report = {**DEFECT, "tasks": ["a"]}
        self.finish("look", f"## Verification\nunit-test-verified\nFindings: {json.dumps([report])}\n")

        def advice(name):
            return next(i for i in self.ok("next")["verification"] if i["check"] == name)
        self.assertEqual((advice("again")["advice"], advice("check-b")["advice"]), ("wait", "run"))
        self.q_ok("triage", "--finding", "look@1:failure", "--disposition", "fix", "--task", "fix")
        self.assertEqual(advice("again")["waitsFor"], ["fix"])
        self.launch("fix")
        self.finish("fix")
        self.assertEqual(advice("again")["advice"], "run")


class SeatedRuns(GoalRuns):
    settings = {"limits": {"concurrent": 2}}

    def test_a_check_takes_the_last_slot_when_finished_work_holds_the_others(self):
        self.use("one")
        self.plan({**self.research, "group": "sources"}, {**self.research, "name": "names", "seat": "general", "group": "sources"},
                  {**{k: v for k, v in self.review.items() if k != "dependsOn"}, "verifies": "dates"},
                  rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("init")
        self.enter()
        self.observe()
        self.attempt("dates")
        self.observe()
        found, = self.ok("next")["verification"]
        self.assertEqual(found["advice"], "run", found)
        self.assertIn("keeps its own until this check passes", found["reason"])

    def test_a_nearly_spent_launch_budget_is_not_a_shortage_of_slots(self):
        self.settings = {"limits": {"concurrent": 6}}
        self.setUp()
        self.use("one")
        self.plan({**self.research, "group": "sources"}, {**self.research, "name": "names", "seat": "general", "group": "sources"},
                  {**{k: v for k, v in self.review.items() if k != "dependsOn"}, "verifies": "dates"},
                  rootSlug="one", repoUrl=None, baseBranch=None, acceptanceCriteria=["Do not invent a date"])
        self.ok("init")
        self.enter()
        self.observe()
        self.attempt("dates")
        self.observe()
        test_operations.Operations.ceiling(self, 1, 2)
        found = self.ok("next")
        self.assertEqual((found["free"], found["verification"][0]["advice"]), (1, "wait"))

    def test_a_verifier_can_follow_the_verification_playbook(self):
        self.review = {**self.review, "playbook": "verification"}
        self.begin("one")
        brief = self.quality("brief", "--task", "review").stdout
        self.assertIn("its `verification` playbook", brief)
        self.assertIn("under What I ran or Notes", brief)
