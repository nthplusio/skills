"""The setup questions, from what the owner sees to the limits and models the run then enforces."""

import json
import subprocess
import sys

from test_run import SCRIPT, Workspace

KICKOFF = SCRIPT.with_name("kickoff.py")
SONNET, OPUS = "vendor/general@high", "vendor/judge@medium"


class Kickoff(Workspace):
    settings = {"determination": "low", "limits": {"concurrent": 3},
                "seats": {"general": SONNET, "judgment": OPUS, "lead": "vendor/judge@high"},
                "model_ranks": [["vendor/small", "*"], ["vendor/general"], ["vendor/judge"]]}
    work = [{"name": "dates", "type": "worker", "scopedGoal": "Reconcile dates", "seat": "judgment",
             "seatReason": "Two sources disagree"},
            {"name": "copy", "type": "worker", "scopedGoal": "Copy the table", "seat": "general", "seatReason": "Clear checks"}]

    def kickoff(self, *args, code=0):
        done = subprocess.run([sys.executable, "-B", str(KICKOFF), *args, "--root", str(self.root)],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return json.loads(done.stdout) if code == 0 else done.stderr

    def git(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True, env=self.env)

    def begin(self, fields, *args):
        self.plan(*self.work, **fields)
        return self.ok("init", *args)

    def test_saved_settings_are_recommended_and_accepting_them_permits_nothing_outside(self):
        self.git()
        asked = self.kickoff("questions")
        for line in ("(a) Ask me about anything that changes what I'll get. **(recommended)**",
                     "(b) 3 **(recommended)**", "(a) Nothing leaves the workspace. **(recommended)**"):
            self.assertIn(line, asked["message"])
        done = self.kickoff("apply", "--reply", asked["acceptAll"])
        self.assertEqual(done["recommended"], [])
        self.assertEqual(done["plan"], {
            "determination": "low", "setup": {"from": "owner", "models": "saved", "concurrent": 3},
            "authority": {"pushBranches": False, "openPullRequest": False, "offLimits": []}})
        self.assertEqual(self.kickoff("apply", "--defaults")["plan"]["setup"]["from"], "defaults")

    def test_answers_reach_the_run_and_leave_saved_settings_alone(self):
        self.git()
        saved = (self.root / ".nthplusio-skills/config.json").read_bytes()
        done = self.kickoff("apply", "--reply", "s1c, S2b and S3=4; S4b.")
        begun = self.begin(done["plan"])
        self.assertEqual((begun["determination"]["level"], begun["limits"]["concurrent"]), ("high", 4))
        self.assertTrue(begun["authority"]["pushBranches"])
        self.assertFalse(begun["authority"]["openPullRequest"])
        self.assertEqual({r["name"]: r["model"] for r in self.state()["tasks"]}, {"dates": SONNET, "copy": SONNET})
        self.assertFalse([w for w in begun["warnings"] if "plan.setup" in w])
        self.assertEqual((self.root / ".nthplusio-skills/config.json").read_bytes(), saved)
        # A settings refresh keeps this run's answers; changed answers need one to take effect.
        self.assertEqual(self.ok("sync", "--refresh-settings")["limits"]["after"]["concurrent"], 4)
        done["plan"]["setup"].update(models="strong", concurrent=2)
        self.plan(*self.work, **done["plan"])
        self.assertIn("--refresh-settings", self.refused("sync", seen=False))
        self.assertEqual(self.ok("sync", "--refresh-settings", seen=False)["limits"]["after"]["concurrent"], 2)
        self.assertEqual({r["name"]: r["model"] for r in self.state()["tasks"]}, {"dates": OPUS, "copy": OPUS})

    def test_one_model_may_not_write_a_change_and_run_every_check_of_it(self):
        final = {"name": "final", "type": "verifier", "dependsOn": ["dates", "copy"], "scopedGoal": "Check it all",
                 "seat": "verifier", "seatReason": "Independent check"}
        second = {"name": "use-dates", "type": "verifier", "verifies": "dates", "scopedGoal": "Use the dates",
                  "seat": "general", "seatReason": "The other model"}
        work = [{**t, "pathsAllowed": [f"{t['name']}/**"]} for t in self.work]
        flagged = lambda out: [w.split(":")[0] for w in out["warnings"] if "wrote it and runs every check" in w]
        self.configure(verifier=OPUS)
        self.plan(*work, final)
        self.assertEqual(flagged(self.ok("init")), ["dates"])
        self.plan(*work, final, second)
        self.assertEqual(flagged(self.ok("sync", seen=False)), [])
        # The stronger answer moves all writing to one model, so another one has to do the checks.
        self.assertIn(f"`{OPUS}` for both, checked by `vendor/top@high`", self.kickoff("questions")["message"])
        strong = self.kickoff("apply", "--reply", "S2c")["plan"]
        self.plan(*work, final, **strong)
        self.assertEqual(flagged(self.ok("sync", "--refresh-settings", seen=False)), [])

    def configure(self, **seats):
        path = self.root / ".nthplusio-skills/config.json"
        config = json.loads(path.read_text())
        config["sections"]["orchestrate"]["seats"].update(lead_hard="vendor/top@high", **seats)
        config["sections"]["orchestrate"]["model_ranks"].append(["vendor/top"])
        path.write_text(json.dumps(config))

    def test_a_partial_reply_keeps_the_rest_and_an_unclear_one_is_refused(self):
        self.git()
        done = self.kickoff("apply", "--reply", "S2c")
        self.assertEqual((done["plan"]["setup"]["models"], done["recommended"]), ("strong", ["S1", "S3", "S4"]))
        for reply in ("S4c but only for docs", "yes", "S1a S1b", "S4d", "S9a", "D1a", "S1=2", "S3=0", ""):
            self.kickoff("apply", "--reply", reply, code=1)
        self.kickoff("apply", code=1)

    def test_a_settled_question_is_not_asked_and_git_questions_need_git(self):
        self.assertNotIn("S4", self.kickoff("questions")["message"])
        self.assertFalse(self.kickoff("apply", "--defaults")["plan"]["authority"]["pushBranches"])
        self.git()
        self.assertNotIn("**S4.", self.kickoff("questions", "--given", "S4c")["message"])
        done = self.kickoff("apply", "--given", "S4c", "--reply", "S1b")
        self.assertTrue(done["plan"]["authority"]["openPullRequest"])
        self.assertIsNone(self.kickoff("questions", "--given", "S1a S2a S3a S4a")["message"])

    def test_only_a_new_goal_led_directly_is_reminded(self):
        warned = lambda out: any("plan.setup is missing" in w for w in out["warnings"])
        first = self.begin({})
        self.assertTrue(warned(first))
        self.workspace = self.root / ".orchestrate" / "next"
        self.workspace.mkdir()
        self.assertFalse(warned(self.begin({"rootSlug": "next"}, "--goal", first["goal"])))
        self.workspace = self.root / ".orchestrate" / "slice"
        self.workspace.mkdir()
        self.plan(*self.work, rootSlug="slice")
        self.assertFalse(warned(json.loads(self.run_cli("init", "--depth", 2, writer="sublead").stdout)))
