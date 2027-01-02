import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import brief
import review_config
import risk_proof


class RiskProofTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rules = self.root / "rules.md"
        self.rules.write_text("review-proof: browser independent\n")
        (self.root / "profile.json").write_text(json.dumps({"schema_version": 1, "sections": {"review": {
            "references": {"views": {"files": ["rules.md"]}}}}}))
        self.policy = review_config.resolve(self.root, "profile.json", personal=os.devnull)
        self.item = {"head": "a" * 40, "base": "b" * 40, "references": [
            {"ref": "views", "status": "checked", "note": "Changed login page"}]}
        self.run_record = {"head": self.item["head"], "base": self.item["base"], "environment": "test container",
                           "location": "runs/7/log", "result": "pass", "gaps": []}

    def test_brief_names_configured_proof(self):
        self.assertIn("views: browser, independent", brief.brief(12, self.item["head"], [], self.root, "profile.json"))

    def test_empty_list_cannot_cancel_a_configured_requirement(self):
        with self.assertRaisesRegex(ValueError, "browser"):
            risk_proof.require(dict(self.item, required_proof=[]), self.policy)
        (self.root / "profile.json").write_text(json.dumps({"schema_version": 1, "sections": {"review": {
            "references": {"views": {"mode": "disable"}}}}}))
        disabled = review_config.resolve(self.root, "profile.json", personal=os.devnull)
        self.assertEqual(risk_proof.require({}, disabled), set())

    def test_applicability_requires_an_explicit_disposition(self):
        for refs in (None, [], self.item["references"] * 2, [{"ref": "views", "status": "open", "note": "pending"}],
                     [{"ref": "views", "status": "na", "note": " "}]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                risk_proof.require(dict(self.item, references=refs), self.policy)
        self.item["references"][0].update(status="na", note="Only README changed")
        self.assertEqual(risk_proof.require(self.item, self.policy), set())
        ordinary = review_config.resolve(self.root, personal=os.devnull)
        self.assertEqual(risk_proof.require({}, ordinary), set())
        self.assertEqual(risk_proof.require({"required_proof": ["independent"]}, ordinary), {"independent"})
        for kinds in (None, "browser", ["typo"], ["browser"]):
            with self.subTest(kinds=kinds), self.assertRaises(ValueError):
                risk_proof.require(dict(self.item, required_proof=kinds), self.policy)
        self.rules.write_text("review-proof: browzer")
        with self.assertRaises(ValueError):
            risk_proof.require(self.item, self.policy)
        self.rules.unlink()
        with self.assertRaises(ValueError):
            risk_proof.require(self.item, self.policy)

    def test_browser_needs_observed_rendered_states_on_both_pins(self):
        browser = dict(self.run_record, browser="Chromium", page="/login", rendered=True,
                       states={"dark 390px": "Submit visible without scrolling"})
        for change in ({"head": "c" * 40}, {"base": None}, {"result": "fail"}, {"gaps": ["dark untested"]},
                       {"gaps": None}, {"environment": ""}, {"location": " "}, {"rendered": False},
                       {"states": ["dark"]}, {"states": {"dark": ""}}, {"exit_code": 7}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                risk_proof.require(dict(self.item, proof={"browser": dict(browser, **change)}), self.policy)
        self.item["proof"] = {"browser": browser}
        self.assertEqual(risk_proof.require(self.item, self.policy), {"browser", "independent"})

    def test_identity_binds_rename_to_unapplied_history_and_checksum(self):
        identity = dict(self.run_record, old="db/01.sql", new="db/02.sql", history="schema_history: no row",
                        checksum="runner CRC 123", applied=False)
        self.item.update(required_proof=["migration-identity"], proof={"migration-identity": [identity]})
        ordinary = review_config.resolve(self.root, personal=os.devnull)
        self.assertEqual(risk_proof.require(self.item, ordinary), {"migration-identity"})
        risk_proof.require_identity(self.item, "db/01.sql", "db/02.sql")
        with self.assertRaises(ValueError):
            risk_proof.require_identity(self.item, "db/01.sql", "db/03.sql")
        for change in ({"history": ""}, {"checksum": ""}, {"applied": None}, {"applied": True}, {"base": "c" * 40}):
            self.item["proof"]["migration-identity"] = [dict(identity, **change)]
            with self.subTest(change=change), self.assertRaises(ValueError):
                risk_proof.require(self.item, ordinary)

    def test_real_engine_requires_data_and_successful_recovery(self):
        self.rules.write_text("review-proof: migration-runtime")
        policy = review_config.resolve(self.root, "profile.json", personal=os.devnull)
        states = {name: {"result": "pass", "observed": observation} for name, observation in
                  [("forward", "v2 installed"), ("data", "12 rows retained"), ("rollback", "v1 restored")]}
        runtime = dict(self.run_record, engine="PostgreSQL 16", mode="real", disposable=True, states=states)
        for change in ({"mode": "simulation"}, {"disposable": False}, {"engine": ""},
                       {"states": dict(states, restore=states["rollback"], rollback={"result": "fail", "observed": "constraint error"})},
                       {"states": dict(states, data=None)}, {"states": {"forward": states["forward"]}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                risk_proof.require(dict(self.item, proof={"migration-runtime": dict(runtime, **change)}), policy)
        self.item["proof"] = {"migration-runtime": runtime}
        self.assertEqual(risk_proof.require(self.item, policy), {"migration-runtime"})
        states["restore"] = states.pop("rollback")
        self.assertEqual(risk_proof.require(self.item, policy), {"migration-runtime"})

    def test_manifest_does_not_turn_zero_exit_into_acceptance(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                        "commit", "--allow-empty", "-qm", "head"], cwd=self.root, check=True)
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        manifest = self.root / "run.json"
        subprocess.run([sys.executable, "-B", str(SCRIPTS / "verification_session.py"), "--head", head,
                        "--base", head, "--manifest", str(manifest), "--state", "login", "--expected", "visible",
                        "--environment", "test container", "--location", "runs/7/log", "--", "true"], cwd=self.root, check=True)
        record = json.loads(manifest.read_text())
        self.assertEqual((record["environment"], record["location"], record["result"]), ("test container", "runs/7/log", "unverified"))
