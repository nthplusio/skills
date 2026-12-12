import json
import os
import subprocess
import sys
import tempfile
import unittest

GUARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "agent-guard.py")


def guard(payload, *args, cwd=None):
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run([sys.executable, "-I", GUARD, *args], input=raw, capture_output=True, text=True, cwd=cwd)


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(dir=os.path.expanduser("~"))
        self.addCleanup(lambda: os.rmdir(self.repo))

    def assertBlocked(self, payload, *args):
        result = guard(payload, *args, cwd=self.repo)
        self.assertEqual(result.returncode, 2, f"allowed: {payload}")
        self.assertIn("agent-guard: blocked:", result.stderr)
        return result

    def assertAllowed(self, payload, *args):
        result = guard(payload, *args, cwd=self.repo)
        self.assertEqual(result.returncode, 0, f"blocked: {payload}: {result.stderr}")
        return result

    def test_destructive_git_is_blocked_and_its_safe_neighbour_is_not(self):
        # Catches: a pattern so broad it blocks routine Git, or so narrow it misses a flag spelling.
        pairs = [
            ("git push --force origin feat", "git push --force-with-lease origin feat"),
            ("git push -f origin feat", "git push -u origin feat"),
            ("git push origin +feat", "git push origin feat --follow-tags"),
            ("git push --force-with-lease origin main", "git push --force-with-lease origin maintenance"),
            ("git reset --hard HEAD~1", "git reset --soft HEAD~1"),
            ("git clean -fdx", "git clean -n"),
            ("git checkout -- .", "git checkout -- src/app.ts"),
            ("git restore .", "git restore src/app.ts"),
            ("git branch -D feat", "git branch -d feat"),
            ("git restore --staged --worktree .", "git restore --staged ."),
            ("git push origin main --force-with-lease", "git push --force-with-lease origin fix-master-doc"),
            ("git push origin HEAD:main --force-with-lease", "git push origin HEAD:main"),
            ("git push --delete origin feat", "git push --tags origin"),
            ("git push origin :main", "git push origin feat:feat"),
            ("git push -d origin feat", "git push -u origin feat"),
            ("git push -du origin feat", "git push origin feat -o 'mr.title=x :y'"),
            ("git branch --delete --force feat", "git branch --delete feat"),
            ("git branch -df feat", "git branch -f feat HEAD"),
        ]
        for blocked, allowed in pairs:
            self.assertBlocked({"tool_input": {"command": blocked}})
            self.assertAllowed({"tool_input": {"command": allowed}})

    def test_git_global_options_and_paths_do_not_hide_the_subcommand(self):
        # Catches: anchoring rules at `git <subcommand>` while agents write `git -C dir ...` to avoid cd.
        for command in ["git -C x reset --hard", "git -C ../app reset --hard origin/main", "git -C . push --force origin main",
                        "git --no-pager reset --hard", "git -c core.x=y clean -fd", "/usr/bin/git reset --hard",
                        "git --git-dir=.git --work-tree=. branch -D feat", 'git -C "my dir" reset --hard',
                        'git push origin main "--force"', "git 'reset' --hard", "sudo -u x git reset --hard"]:
            self.assertBlocked({"command": command})
        self.assertAllowed({"command": "git -C ../app status"})
        self.assertAllowed({"command": "git --no-pager log -n 3"})

    def test_a_command_wrapped_in_a_shell_is_checked(self):
        self.assertBlocked({"command": 'bash -lc "git push --force origin feat"'})
        self.assertBlocked({"command": "sh -c 'git reset --hard'"})
        self.assertAllowed({"command": "bash -c 'npm test'"})

    def test_prose_that_mentions_a_blocked_command_is_not_a_command(self):
        # Catches: matching SQL anywhere in the line, which blocks commit messages and searches.
        self.assertAllowed({"command": 'git commit -m "docs: explain the drop schema step"'})
        self.assertAllowed({"command": 'git log --grep="drop database"'})
        # Catches: splitting at a parenthesis inside a quoted message, which turns its text into a command.
        self.assertAllowed({"command": 'git commit -m "fix: retry (was git reset --hard)"'})
        self.assertAllowed({"command": "git commit -m 'note (git push --force is blocked)'"})
        self.assertBlocked({"command": 'echo "$(cat .env)"'})
        self.assertBlocked({"command": "(git reset --hard)"})
        # Catches: a quote-aware split fooled by heredocs, comments, escapes or quotes inside substitutions.
        for hidden in ["cat <<EOF\ndon't\nEOF\ngit reset --hard", "git commit -F - <<'EOF'\nIt's fixed\nEOF\ngit reset --hard",
                       "echo hi # don't\ngit reset --hard", 'echo \\"; git reset --hard; echo \\"',
                       "echo \\'; git reset --hard", 'echo "a\\\\"; git reset --hard',
                       'echo "$(echo "x"; git reset --hard)"', 'echo "`echo "x"; git reset --hard`"',
                       'echo "$(case x in x) echo;; esac; git reset --hard)"']:
            self.assertBlocked({"command": hidden})
        self.assertAllowed({"command": 'git commit -m "closes #12"'})
        self.assertBlocked({"command": "psql -c 'DROP DATABASE app'"})
        self.assertBlocked({"command": "echo 'DROP DATABASE app;' | psql"})
        self.assertBlocked({"command": 'psql -c "SELECT 1; DROP DATABASE app"'})
        self.assertBlocked({"command": "docker compose exec db psql -U postgres -c 'DROP DATABASE app'"})
        self.assertBlocked({"command": "dropdb app"})
        self.assertBlocked({"command": "npx prisma migrate reset --force"})

    def test_a_blocked_command_hidden_in_a_chain_is_found(self):
        # Catches: checking only the first word of the whole command line.
        self.assertBlocked({"command": "npm test && git reset --hard"})
        self.assertBlocked({"command": "cd app; sudo git clean -f"})
        self.assertBlocked({"command": "echo $(cat .env)"})

    def test_rm_is_limited_to_the_working_directory_and_scratch(self):
        self.assertAllowed({"command": "rm -rf build node_modules"})
        self.assertAllowed({"command": "rm -rf /tmp/scratch-run"})
        self.assertAllowed({"command": "rm notes.txt ../sibling.txt"})
        self.assertBlocked({"command": "rm -rf ."})
        self.assertBlocked({"command": "rm -rf ../other-repo"})
        self.assertBlocked({"command": "rm -rf ~/projects"})
        self.assertBlocked({"command": "rm -r /tmp"})

    def test_secret_reads_are_blocked_but_templates_and_setup_are_not(self):
        # Catches: blocking every mention of .env, which would stop the agent from ignoring or creating it.
        self.assertBlocked({"command": "cat .env"})
        self.assertBlocked({"command": "grep KEY config/.env.local"})
        self.assertBlocked({"tool_name": "Read", "tool_input": {"file_path": "/repo/.env"}})
        self.assertBlocked({"file_path": "/repo/certs/server.pem"})
        self.assertBlocked({"tool_name": "read_file", "tool_input": {"absolute_path": "/repo/.env"}})
        self.assertBlocked({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "glob": ".env*"}})
        self.assertAllowed({"command": "cat .env.example"})
        self.assertAllowed({"command": "cp .env.example .env"})
        self.assertBlocked({"command": "rm -f .env"})
        self.assertBlocked({"command": "git config --unset core.hooksPath; rm -f .env"})
        self.assertAllowed({"command": "rm -f .env.example notes.txt"})
        self.assertBlocked({"command": "mv .env /tmp/x"})
        self.assertBlocked({"command": ": > .env"})
        self.assertAllowed({"command": "npm test > out.log 2>&1"})
        self.assertAllowed({"command": "echo .env >> .gitignore"})
        self.assertAllowed({"tool_input": {"file_path": "/repo/src/env.ts"}})
        self.assertAllowed({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "glob": "*.ts"}})
        self.assertAllowed({"tool_name": "Grep", "tool_input": {"pattern": "KEY", "glob": "*"}})
        # Catches: treating a glob that excludes secret files as one that reads them.
        self.assertAllowed({"command": "rg KEY --glob '!*.pem' --glob '!.env*'"})
        self.assertBlocked({"command": "rg KEY --glob='*.pem'"})
        self.assertBlocked({"command": "rg KEY -g .env"})

    def test_every_payload_shape_reaches_the_same_decision(self):
        # Catches: an adapter whose payload shape the guard silently ignores, which fails open.
        shapes = [
            {"tool_name": "Bash", "tool_input": {"command": "git reset --hard"}},  # Claude Code, Codex, Gemini
            {"command": "git reset --hard", "cwd": self.repo},  # Cursor beforeShellExecution
            {"toolName": "bash", "toolArgs": json.dumps({"command": "git reset --hard"})},  # Copilot camelCase
            {"tool_input": {"command": "git reset --hard"}, "command": "git reset --hard"},  # Amp adapter
            "git reset --hard",  # plain text
        ]
        for shape in shapes:
            self.assertBlocked(shape)
        result = guard("", "--json", json.dumps(shapes[0]), cwd=self.repo)
        self.assertEqual(result.returncode, 2)

    def test_cursor_and_copilot_modes_answer_in_json(self):
        # Catches: Cursor blocking every command on empty output, and Copilot running a tool the guard
        # rejected, because Copilot treats exit 2 as a warning.
        allowed = self.assertAllowed({"command": "npm test"}, "--cursor")
        self.assertEqual(json.loads(allowed.stdout), {"permission": "allow"})
        blocked = self.assertAllowed({"command": "git branch -D x"}, "--cursor")
        self.assertEqual(json.loads(blocked.stdout)["permission"], "deny")
        self.assertEqual(self.assertAllowed({"command": "npm test"}, "--copilot").stdout, "")
        blocked = self.assertAllowed({"tool_input": {"command": "git branch -D x"}}, "--copilot")
        decision = json.loads(blocked.stdout)
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("git branch -d", decision["permissionDecisionReason"])

    def test_unknown_tools_and_empty_input_are_allowed(self):
        self.assertAllowed({"tool_name": "WebSearch", "tool_input": {"query": "git reset --hard"}})
        self.assertAllowed("")


if __name__ == "__main__":
    unittest.main()
