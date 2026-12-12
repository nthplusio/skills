#!/usr/bin/env python3
"""Synthetic repositories for this skill's evals and tests.

Usage: python3 fixtures.py NAME DEST   (NAME: bare, partial, bloated, monorepo, polyglot)

The repositories are built on demand rather than checked in, because the pack
exports no dotfiles such as `.github/` or `.env`. Each one is a Git repository
with one commit; files in UNTRACKED are written after the commit.
"""

import json
import os
import subprocess
import sys

STYLE_RULES = [f"- Style rule {n}: use two-space indentation and single quotes in file group {n}." for n in range(1, 81)]
OVERVIEW = [f"The `module_{n}` package handles part {n} of the order pipeline and talks to module_{n + 1}." for n in range(1, 61)]

FIXTURES = {
    # No instructions, hooks, CI or setup; a tracked-looking .env that Git does not ignore.
    "bare": {
        "files": {
            "package.json": json.dumps({"name": "bare", "scripts": {"test": "node --test"}}, indent=2),
            "package-lock.json": "{}",
            "README.md": "# bare\n\nA small library.\n",
            "src/index.js": "export const add = (a, b) => a + b\n",
            "src/index.test.js": "import test from 'node:test'\n",
        },
        "untracked": {".env": "API_KEY=placeholder\n"},
    },
    # Claude Code user with a hook and CI, but CI skips typecheck and there is no verify command.
    "partial": {
        "files": {
            "package.json": json.dumps({"name": "partial", "scripts": {
                "lint": "eslint .", "typecheck": "tsc --noEmit", "test": "vitest run", "dev": "vite"}}, indent=2),
            "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
            "CLAUDE.md": "# partial\n\nRun `pnpm test` before committing.\n",
            ".claude/settings.json": json.dumps({"permissions": {"allow": ["Bash(pnpm test)"]}}, indent=2),
            ".husky/pre-commit": "pnpm lint\n",
            ".github/workflows/ci.yml": "jobs:\n  check:\n    steps:\n      - run: pnpm run lint\n      - run: pnpm test\n",
            ".env.example": "API_KEY=\n",
            ".gitignore": "node_modules\n.env\n",
            "vitest.config.ts": "export default {}\n",
            "src/app.test.ts": "test('x', () => {})\n",
        },
        "untracked": {".env": "API_KEY=placeholder\n"},
    },
    # Python project whose AGENTS.md is long and whose CLAUDE.md is a diverging copy.
    "bloated": {
        "files": {
            "AGENTS.md": "\n".join(["# Orders service", "", "## Overview", *OVERVIEW, "", "## Style guide", *STYLE_RULES,
                                    "", "## Commands", "Run `make test`."]) + "\n",
            "CLAUDE.md": "# Orders service\n\nRun `make check`.\n",
            "pyproject.toml": "[project]\nname = 'orders'\n\n[tool.ruff]\nline-length = 100\n\n[tool.pytest.ini_options]\naddopts = '-q'\n",
            "uv.lock": "version = 1\n",
            "Makefile": "test:\n\tpytest\n\nlint:\n\truff check .\n",
            "tests/test_orders.py": "def test_total():\n    assert True\n",
        },
        "untracked": {},
    },
    # pnpm monorepo: two apps, a library that follows the root, and one with its own test runner.
    "monorepo": {
        "files": {
            "package.json": json.dumps({"name": "mono", "private": True, "scripts": {"test": "vitest run", "lint": "eslint ."}}, indent=2),
            "pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
            "pnpm-workspace.yaml": "packages:\n  - 'apps/*'\n  - 'packages/*'\n",
            "AGENTS.md": "# mono\n\n- Verify: `pnpm lint && pnpm test`\n",
            "apps/web/package.json": json.dumps({"name": "web", "scripts": {"dev": "vite", "test": "vitest run"}}),
            "apps/api/package.json": json.dumps({"name": "api", "scripts": {"start": "node server.js"}}),
            "packages/ui/package.json": json.dumps({"name": "ui", "scripts": {"test": "vitest run"}}),
            "packages/legacy/package.json": json.dumps({"name": "legacy", "scripts": {"test": "jest"}}),
        },
        "untracked": {},
    },
    # Polyglot monorepo with no JS workspace: a uv workspace at the root, pnpm only inside apps/web, an app with
    # no manifest at its top, Justfile recipes with defaulted parameters, and CI that runs lefthook jobs by name.
    "polyglot": {
        "files": {
            "pyproject.toml": "[project]\nname = 'root'\n\n[tool.uv.workspace]\nexclude = [\"apps/old\"]\n"
                              "members = [\"apps/api\", \"apps/devtools\", \"apps/airflow/dags\", \"apps/airflow/plugins/sensors\","
                              " \"tools/codegen\"]\n",
            "apps/airflow/plugins/sensors/pyproject.toml": "[project]\nname = 'sensors'\n",
            "services/billing/pom.xml": "<project/>\n",
            "services/billing/src/Main.java": "class Main {}\n",
            "services/gateway/cmd/gateway/server/go.mod": "module gateway\n",
            "services/gateway/cmd/gateway/server/main.go": "package main\n",
            "apps/postgres/init.sql": "CREATE TABLE t (id int);\n",
            "apps/postgres/README.md": "# postgres\n",
            "tools/codegen/pyproject.toml": "[project]\nname = 'codegen'\n",
            "uv.lock": "version = 1\n",
            "apps/api/pyproject.toml": "[project]\nname = 'api'\n",
            "apps/api/main.py": "app = None\n",
            "apps/devtools/pyproject.toml": "[project]\nname = 'devtools'\n",
            "apps/web/package.json": json.dumps({"name": "web", "scripts": {"dev": "next dev", "test": "vitest run"}}),
            "apps/web/pnpm-lock.yaml": "lockfileVersion: '9.0'\n",
            "apps/airflow/AGENTS.md": "# airflow\n",
            "apps/airflow/dags/pyproject.toml": "[project]\nname = 'dags'\n",
            "Justfile": "\n".join([
                'set shell := ["bash", "-c"]', 'version := "1"', "alias d := dev", "",
                'dev *args="":', "    uv run python -m dev {{args}}", "",
                'doctor mode="":', "    ./scripts/doctor.sh {{mode}}", "",
                'worktree NAME BASE="staging":', "    git worktree add ../{{NAME}} {{BASE}}", "",
                "api-push tag:", "    echo {{tag}}", "",
                "ci-fast:", "    lefthook run pre-push --job api-pytest-full", ""]),
            "lefthook.yml": "\n".join([
                "pre-push:", "  piped: true", "  jobs:",
                "    - name: api-ruff", "      run: cd apps/api && uv run ruff check .",
                "    - name: api-pytest-selected", "      run: uv run pytest",
                "    - name: web-lint-full", "      run: pnpm --dir apps/web lint",
                "    - name: lint", "      run: uv run ruff check .", ""]),
            ".github/workflows/ci.yml": "jobs:\n  api:\n    steps:\n      - run: scripts/pre-push/ci-stage api-pytest uv run pytest\n"
                                        "      - run: pnpm --dir apps/web run lint\n",
        },
        "untracked": {},
    },
}


def _write(dest, files):
    for rel, content in files.items():
        path = os.path.join(dest, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)


def materialize(name, dest):
    """Build fixture NAME as a one-commit Git repository at DEST and return DEST."""
    fixture = FIXTURES[name]
    os.makedirs(dest, exist_ok=True)
    _write(dest, fixture["files"])
    env = {**os.environ, "GIT_AUTHOR_NAME": "fixture", "GIT_AUTHOR_EMAIL": "fixture@example.com",
           "GIT_COMMITTER_NAME": "fixture", "GIT_COMMITTER_EMAIL": "fixture@example.com"}
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
        subprocess.run(["git", "-C", dest, "-c", "commit.gpgsign=false", *args], check=True, env=env)
    _write(dest, fixture["untracked"])
    return dest


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in FIXTURES:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    print(materialize(sys.argv[1], sys.argv[2]))
