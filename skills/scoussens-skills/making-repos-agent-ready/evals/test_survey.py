import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SURVEY = os.path.join(HERE, "..", "scripts", "survey.py")
sys.path.insert(0, HERE)
from fixtures import materialize  # noqa: E402


def run_survey(root):
    out = subprocess.run([sys.executable, "-I", SURVEY, "--root", root], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class SurveyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def build(self, name):
        return materialize(name, os.path.join(self.tmp.name, name))

    def test_bare_repo_reports_absences_and_an_unignored_env_file(self):
        # Catches: inventing a verify command or hooks, or missing a secret file Git would commit.
        result = run_survey(self.build("bare"))
        self.assertEqual(result["instructions"], [])
        self.assertEqual(result["ci"], [])
        self.assertEqual(result["agents"], {})
        self.assertEqual(result["package_managers"], ["npm"])
        self.assertEqual([c["run"] for c in result["commands"] if c["role"] == "test"], ["npm run test"])
        self.assertFalse(any(c["role"] == "verify" for c in result["commands"]))
        self.assertEqual(result["secrets"]["env_files_present"], [".env"])
        self.assertFalse(result["secrets"]["gitignore_mentions_env"])

    def test_partial_repo_finds_claude_hook_and_ci_that_skips_typecheck(self):
        # Catches: reporting an ignored .env, using npm for a pnpm repo, or crediting CI with checks it never runs.
        result = run_survey(self.build("partial"))
        self.assertEqual(result["agents"]["claude-code"]["allow_rules"], 1)
        self.assertEqual(result["agents"]["claude-code"]["deny_rules"], 0)
        self.assertEqual(result["hooks"]["husky"], [".husky/pre-commit"])
        self.assertEqual(result["secrets"]["env_files_present"], [])
        self.assertEqual(result["environment"]["env_templates"], [".env.example"])
        self.assertEqual(result["ci"][0]["mentions"], ["pnpm run lint", "pnpm run test"])
        self.assertIn("vitest", result["tests"]["frameworks"])

    def test_bloated_instructions_are_measured_not_judged(self):
        result = run_survey(self.build("bloated"))
        files = {f["path"]: f for f in result["instructions"]}
        self.assertGreater(files["AGENTS.md"]["lines"], 100)
        self.assertNotIn("symlink_to", files["CLAUDE.md"])
        self.assertEqual(result["python_tools"], ["pytest", "ruff"])
        self.assertEqual(sorted(c["run"] for c in result["commands"]), ["make lint", "make test"])

    def test_monorepo_separates_apps_from_libraries_and_flags_own_tooling(self):
        # Catches: treating every package as an app, or missing a package whose test runner differs from the root's.
        apps = {a["path"]: a for a in run_survey(self.build("monorepo"))["apps"]}
        self.assertEqual(apps["apps/web"]["kind"], "app")
        self.assertEqual(apps["apps/api"]["kind"], "app")
        self.assertEqual(apps["packages/ui"]["kind"], "library")
        self.assertEqual(apps["packages/ui"]["own_tooling"], [])
        self.assertEqual(apps["packages/legacy"]["own_tooling"], ["test"])

    def test_polyglot_monorepo_without_a_js_workspace(self):
        # Catches: finding apps only through JS workspace globs, counting only root lockfiles, dropping just
        # recipes whose parameters have defaults, and missing CI that runs hook jobs by name.
        result = run_survey(self.build("polyglot"))
        apps = {a["path"]: a for a in result["apps"]}
        # apps/airflow/dags is a uv member one level inside apps/airflow, so it is part of that scope; the deeper
        # plugins/sensors member keeps its own entry, because apps/airflow's manifests do not reach it.
        self.assertEqual(sorted(apps), ["apps/airflow", "apps/airflow/plugins/sensors", "apps/api", "apps/devtools",
                                        "apps/postgres", "apps/web", "services/billing", "services/gateway",
                                        "tools/codegen"])
        self.assertEqual(apps["tools/codegen"]["kind"], "library")
        # Catches: calling a service "other" because its manifest is not a Node or Python file, or sits deep.
        self.assertEqual(apps["apps/postgres"]["kind"], "other")
        self.assertEqual(apps["services/billing"]["kind"], "app")
        self.assertEqual(apps["services/billing"]["manifests"], ["pom.xml"])
        self.assertEqual(apps["services/gateway"]["kind"], "app")
        self.assertEqual(apps["apps/airflow"]["kind"], "app")
        self.assertEqual(apps["apps/web"]["lockfiles"], ["pnpm-lock.yaml"])
        self.assertEqual(apps["apps/airflow"]["manifests"], ["dags/pyproject.toml"])
        self.assertEqual(apps["apps/api"]["manifests"], ["pyproject.toml"])
        self.assertEqual(result["package_managers"], ["pnpm", "uv"])
        just = [c["name"] for c in result["commands"] if c["source"] == "Justfile"]
        self.assertEqual(just, ["dev", "doctor", "worktree", "api-push", "ci-fast"])
        self.assertEqual([j["name"] for j in result["hooks"]["jobs"]],
                         ["api-ruff", "api-pytest-selected", "web-lint-full", "lint"])
        # `lint` appears in CI as a plain word, not as the hook job, and web-lint-full is never run by name.
        self.assertEqual(result["ci"][0]["hook_jobs"], ["pre-push:api-pytest-selected"])

    def test_agents_without_config_are_found_from_commit_trailers(self):
        # Catches: reporting only agents that keep config files, which misses agents that commit here.
        root = self.build("partial")
        env = {**os.environ, "GIT_AUTHOR_NAME": "dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
               "GIT_COMMITTER_NAME": "dev", "GIT_COMMITTER_EMAIL": "dev@example.com"}
        commit = lambda message, *extra: subprocess.run(
            ["git", "-C", root, "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", message, *extra],
            check=True, env=env)
        commit("fix: a\n\nAmp-Thread-ID: https://ampcode.com/threads/T-1")
        commit("fix: b\n\nAmp-Thread-ID: https://ampcode.com/threads/T-2")
        commit("fix: c", "--author", "Cursor Agent <cursoragent@cursor.com>")
        commit("fix: d\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        commit("docs: mention codex in passing\n\nCo-authored-by: Claude Monet <claude.monet@example.com>")
        commit("feat: e\n\nCo-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>")
        # Catches: a window so short that an agent whose last commit is a few weeks old drops out. A busy
        # monorepo had 164 Copilot trailers, all older than its last 500 commits.
        later = "".join(f"commit refs/heads/main\ncommitter dev <dev@example.com> 1700000000 +0000\ndata 10\nchore {n:04d}\n"
                        + ("from refs/heads/main^0\n" if n == 0 else "") for n in range(600))
        subprocess.run(["git", "-C", root, "fast-import", "--quiet"], input=later, text=True, check=True)
        agents = run_survey(root)["agents"]
        self.assertEqual(agents["copilot"], {"commits": 1})
        self.assertEqual(agents["amp"], {"commits": 2})
        self.assertEqual(agents["cursor"], {"commits": 1})
        self.assertEqual(agents["claude-code"]["commits"], 1)
        self.assertEqual(agents["claude-code"]["allow_rules"], 1)
        self.assertNotIn("codex", agents)

    def test_survey_leaves_the_repository_unchanged(self):
        # Catches: `git status` refreshing a stale index, which rewrites .git/index in the surveyed repository.
        root = self.build("partial")
        os.utime(os.path.join(root, "package.json"))
        index = os.path.join(root, ".git", "index")
        status = lambda: subprocess.run(["git", "--no-optional-locks", "-C", root, "status", "--porcelain", "--ignored"],
                                        capture_output=True, text=True, check=True).stdout
        before, stamp = status(), os.stat(index).st_mtime_ns
        run_survey(root)
        self.assertEqual(status(), before)
        self.assertEqual(os.stat(index).st_mtime_ns, stamp)

    def test_malformed_settings_and_outside_workspaces_do_not_break_the_survey(self):
        root = os.path.join(self.tmp.name, "odd")
        files = {
            "CLAUDE.md": "# odd\n",
            ".claude/settings.json": '{"permissions": [], "hooks": [1]}',
            ".nthplusio-skills/config.json": '{"sections": [1]}',
            "package.json": '{"workspaces": ["../*"], "scripts": {"test": "vitest", "test:unit": "vitest"}}',
            ".github/workflows/ci.yml": "steps:\n  - run: npm run test:unit\n",
        }
        for rel, content in files.items():
            os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
            with open(os.path.join(root, rel), "w") as handle:
                handle.write(content)
        result = run_survey(root)
        self.assertEqual(result["agents"]["claude-code"]["allow_rules"], 0)
        self.assertIsNone(result["tracker_config_keys"])
        self.assertEqual(result["apps"], [])
        self.assertEqual(result["ci"][0]["mentions"], ["npm run test:unit"])

    def test_a_directory_outside_git_is_walked(self):
        root = os.path.join(self.tmp.name, "plain")
        os.makedirs(os.path.join(root, "node_modules", "dep"))
        with open(os.path.join(root, "AGENTS.md"), "w") as handle:
            handle.write("# plain\n")
        with open(os.path.join(root, "node_modules", "dep", "AGENTS.md"), "w") as handle:
            handle.write("# dep\n")
        result = run_survey(root)
        self.assertFalse(result["git"]["is_repository_root"])
        self.assertEqual([f["path"] for f in result["instructions"]], ["AGENTS.md"])


if __name__ == "__main__":
    unittest.main()
