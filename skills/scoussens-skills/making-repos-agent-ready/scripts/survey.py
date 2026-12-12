#!/usr/bin/env python3
"""Inventory what a repository gives an AI coding agent, without changing it.

Usage: python3 survey.py [--root PATH]

Prints one JSON object. Every field is an observation from files or local Git
state; hosted settings such as branch protection are never visible here and are
listed under `not_observed`. Role guesses and CI mentions are name-based
heuristics, so treat them as leads to confirm by running the command.
"""

import argparse
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", "target", ".turbo", ".cache"}

ROLE_WORDS = [
    ("verify", ("verify", "check", "ci", "validate", "precommit", "pre-commit")),
    ("typecheck", ("typecheck", "type-check", "types", "tsc", "mypy", "pyright")),
    ("test", ("test", "tests", "spec", "e2e", "pytest")),
    ("lint", ("lint", "eslint", "ruff", "clippy")),
    ("format", ("format", "fmt", "prettier")),
    ("build", ("build", "compile")),
    ("setup", ("setup", "bootstrap", "init", "install", "prepare")),
    ("run", ("dev", "start", "serve", "preview", "watch")),
]

LOCKFILES = {
    "package-lock.json": "npm", "pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lockb": "bun", "bun.lock": "bun",
    "uv.lock": "uv", "poetry.lock": "poetry", "Pipfile.lock": "pipenv", "requirements.txt": "pip",
    "Cargo.lock": "cargo", "go.sum": "go", "Gemfile.lock": "bundler", "composer.lock": "composer",
}

INSTRUCTION_PATTERNS = [
    "AGENTS.md", "*/AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "*/CLAUDE.md", "CLAUDE.local.md", "GEMINI.md",
    ".cursorrules", ".cursor/rules/*", ".claude/rules/*", ".github/copilot-instructions.md",
    ".github/instructions/*", ".windsurfrules",
]

SETUP_PATTERNS = [
    "scripts/setup*", "scripts/bootstrap*", "script/setup", "script/bootstrap", "bin/setup", "bin/bootstrap",
    "init.sh", "setup.sh", "bootstrap.sh", ".agents/setup", "Brewfile",
]
ENV_TEMPLATES = [".env.example", ".env.sample", ".env.template", ".env.dist", "example.env"]
VERSION_PINS = [".nvmrc", ".node-version", ".python-version", ".tool-versions", "mise.toml", ".mise.toml",
                "rust-toolchain.toml", "rust-toolchain", ".ruby-version", "go.mod"]
CI_PATTERNS = [
    (".github/workflows/*.yml", "github-actions"), (".github/workflows/*.yaml", "github-actions"),
    (".gitlab-ci.yml", "gitlab-ci"), (".circleci/config.yml", "circleci"), ("azure-pipelines.yml", "azure"),
    ("bitbucket-pipelines.yml", "bitbucket"), ("Jenkinsfile", "jenkins"), (".buildkite/*", "buildkite"),
]
TEST_CONFIGS = [
    ("vitest.config.*", "vitest"), ("jest.config.*", "jest"), ("playwright.config.*", "playwright"),
    ("cypress.config.*", "cypress"), ("pytest.ini", "pytest"), ("conftest.py", "pytest"), ("tox.ini", "tox"),
    ("karma.conf.*", "karma"), ("*/playwright.config.*", "playwright"), ("*/vitest.config.*", "vitest"),
    ("*/jest.config.*", "jest"),
]
TEST_FILE_RE = re.compile(r"(^|/)(test_[^/]+\.py|[^/]+_test\.(py|go)|[^/]+\.(test|spec)\.[cm]?[jt]sx?)$")
PR_TEMPLATES = [".github/pull_request_template.md", ".github/PULL_REQUEST_TEMPLATE.md", ".github/PULL_REQUEST_TEMPLATE/*",
                "docs/pull_request_template.md", "PULL_REQUEST_TEMPLATE.md", ".gitlab/merge_request_templates/*"]
ISSUE_TEMPLATES = [".github/ISSUE_TEMPLATE/*", ".github/ISSUE_TEMPLATE.md", ".gitlab/issue_templates/*"]
# Authors and trailers agents leave on commits, which show agents that keep no config in the repository.
COMMIT_MARKERS = {
    "amp": re.compile(r"^Amp-Thread-ID: https://ampcode\.com/threads/T-", re.I | re.M),
    "claude-code": re.compile(r"<noreply@anthropic\.com>|Generated with \[Claude Code\]", re.I | re.M),
    "cursor": re.compile(r"<cursoragent@cursor\.com>", re.I | re.M),
    "codex": re.compile(r"<codex@openai\.com>|chatgpt-codex-connector", re.I | re.M),
    "copilot": re.compile(r"\+Copilot@users\.noreply\.github\.com>|copilot-swe-agent", re.I | re.M),
    "gemini": re.compile(r"gemini-code-assist", re.I | re.M),
}
DELEGATING_RE = re.compile(r"\b(turbo|nx|lerna)\b|\s-r\b|--recursive|--workspaces|\s-ws\b|--filter")


def git(root, *args):
    try:
        out = subprocess.run(["git", "--no-optional-locks", "-C", root, *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def list_files(root, is_git_root):
    """Tracked plus untracked-but-not-ignored files at a Git root; otherwise a filtered walk."""
    if is_git_root:
        out = git(root, "ls-files", "-co", "--exclude-standard", "-z")
        if out is not None:
            return sorted({f for f in out.split("\0") if f})
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            found.append(os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/"))
    return sorted(found)


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def match(files, patterns):
    return [f for f in files if any(fnmatch.fnmatchcase(f, p) for p in patterns)]


def read(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return None


def read_json(root, rel):
    text = read(root, rel)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return {"_error": "invalid JSON"}


def role_of(name, command=""):
    tokens = re.split(r"[^a-z0-9]+", name.lower())
    for role, words in ROLE_WORDS:
        if any(w in tokens for w in words) or name.lower() in words:
            return role
    first = command.split()[0] if command.split() else ""
    for role, words in ROLE_WORDS:
        if first in words:
            return role
    return None


def package_scripts(root, rel, manager):
    data = read_json(root, rel)
    if not isinstance(data, dict) or not isinstance(data.get("scripts"), dict):
        return []
    runner = manager if manager in ("npm", "pnpm", "yarn", "bun") else "npm"
    commands = []
    for name, body in data["scripts"].items():
        body = str(body)
        commands.append({"source": rel, "name": name, "run": f"{runner} run {name}", "body": body, "role": role_of(name, body)})
    return commands


def make_targets(root, rel, tool):
    text = read(root, rel) or ""
    # A just recipe's parameters may carry quoted defaults (`dev *args="":`); `name := value` is an assignment.
    pattern = r"^([A-Za-z0-9_][A-Za-z0-9_.-]*)\s*:(?!=)" if tool == "make" else \
        r"^@?([A-Za-z0-9_][A-Za-z0-9_-]*)(?:\s+[^\s:=\"']+(?:=(?:\"[^\"]*\"|'[^']*'|[^\s:\"']+))?)*\s*:(?!=)"
    names = []
    for line in text.splitlines():
        found = re.match(pattern, line)
        if found and not found.group(1).startswith(".") and found.group(1) not in names:
            names.append(found.group(1))
    return [{"source": rel, "name": n, "run": f"{tool} {n}", "role": role_of(n)} for n in names]


def instruction_files(root, files):
    result = []
    for rel in match(files, INSTRUCTION_PATTERNS):
        full = os.path.join(root, rel)
        text = read(root, rel) or ""
        entry = {"path": rel, "lines": len(text.splitlines()), "words": len(text.split())}
        if os.path.islink(full):
            entry["symlink_to"] = os.readlink(full)
        result.append(entry)
    return result


def commit_agents(root, limit=5000):
    """Count recent commits whose author or trailers name each agent."""
    log = git(root, "log", f"-n{limit}", "--format=%an <%ae>%n%B%x00") or ""
    counts = {}
    for message in log.split("\0"):
        for agent, pattern in COMMIT_MARKERS.items():
            if pattern.search(message):
                counts[agent] = counts.get(agent, 0) + 1
    return counts


def detect_agents(root, files, is_git_root=False):
    """Agents the repository uses: from their config files and from recent commit trailers."""
    present = lambda *patterns: bool(match(files, patterns))
    agents = {}
    if present("CLAUDE.md", "*/CLAUDE.md", ".claude/*", ".claude/*/*", ".mcp.json"):
        settings = as_dict(read_json(root, ".claude/settings.json"))
        perms = as_dict(settings.get("permissions"))
        agents["claude-code"] = {
            "settings": ".claude/settings.json" if ".claude/settings.json" in files else None,
            "allow_rules": len(as_list(perms.get("allow"))),
            "deny_rules": len(as_list(perms.get("deny"))),
            "hook_events": sorted(as_dict(settings.get("hooks")).keys()),
        }
    if present(".agents/setup", ".amp/*", ".amp/*/*", ".agents/skills/*/SKILL.md"):
        agents["amp"] = {"orb_setup": ".agents/setup" if ".agents/setup" in files else None,
                         "hooks": match(files, [".amp/plugins/*"])}
    if present(".cursorrules", ".cursor/*", ".cursor/*/*"):
        agents["cursor"] = {"hooks": match(files, [".cursor/hooks.json"])}
    if present(".codex/*", "AGENTS.override.md"):
        agents["codex"] = {"hooks": match(files, [".codex/hooks.json"])}
    if present(".github/copilot-instructions.md", ".github/workflows/copilot-setup-steps.yml", ".github/instructions/*",
               ".github/hooks/*.json"):
        agents["copilot"] = {"hooks": match(files, [".github/hooks/*.json"])}
    if present("GEMINI.md", ".gemini/*"):
        agents["gemini"] = {}
    for agent, count in (commit_agents(root) if is_git_root else {}).items():
        agents.setdefault(agent, {})["commits"] = count
    if present("AGENTS.md") and not agents:
        agents["agents-md-only"] = {}
    return agents


def project_skills(files):
    skills = []
    for rel in match(files, [".agents/skills/*/SKILL.md", ".claude/skills/*/SKILL.md", ".cursor/skills/*/SKILL.md"]):
        skills.append({"name": rel.split("/")[-2], "path": rel})
    return skills


GIT_HOOKS = ("pre-commit", "pre-push", "commit-msg", "prepare-commit-msg", "post-checkout", "post-merge")


def hook_jobs(root, files):
    """Named jobs in lefthook and pre-commit configs, as {"hook", "name"}; CI may run them by name."""
    jobs = []
    for rel in match(files, ["lefthook.yml", "lefthook.yaml", ".lefthook.yml"]):
        hook, block = None, None
        for line in (read(root, rel) or "").splitlines():
            indent = len(line) - len(line.lstrip(" "))
            top = re.match(r"^([\w-]+):\s*$", line)
            if top:
                hook, block = (top.group(1) if top.group(1) in GIT_HOOKS else None), None
                continue
            if not hook or not line.strip() or line.lstrip().startswith("#"):
                continue
            named = re.match(r"^\s*-\s*name:\s*['\"]?([\w.-]+)", line)
            if named:
                jobs.append({"hook": hook, "name": named.group(1)})
                continue
            if re.match(r"^\s+(commands|scripts):\s*$", line):
                block = [indent, None]
            elif block and indent <= block[0]:
                block = None
            elif block:
                key = re.match(r"^\s+['\"]?([\w.-]+)['\"]?:\s*$", line)
                block[1] = block[1] or indent
                if key and indent == block[1]:
                    jobs.append({"hook": hook, "name": key.group(1)})
    if ".pre-commit-config.yaml" in files:
        for found in re.finditer(r"^\s*-\s*id:\s*['\"]?([\w.-]+)", read(root, ".pre-commit-config.yaml") or "", re.M):
            jobs.append({"hook": "pre-commit", "name": found.group(1)})
    return jobs


def hooks(root, files, is_git_root):
    found = {
        "husky": [f for f in match(files, [".husky/*"]) if not f.startswith(".husky/_")],
        "pre_commit_framework": ".pre-commit-config.yaml" in files,
        "lefthook": bool(match(files, ["lefthook.yml", "lefthook.yaml", ".lefthook.yml"])),
        "githooks_dir": match(files, [".githooks/*"]),
        "core_hooks_path": git(root, "config", "--get", "core.hooksPath") if is_git_root else None,
        "jobs": hook_jobs(root, files),
    }
    pkg = read_json(root, "package.json")
    if isinstance(pkg, dict):
        found["lint_staged"] = "lint-staged" in pkg or bool(match(files, [".lintstagedrc*", "lint-staged.config.*"]))
        found["simple_git_hooks"] = "simple-git-hooks" in pkg
    return found


def mentioned(command, text):
    """True when CI text runs this command, not merely a longer one that starts with it."""
    if re.search(re.escape(command["run"]) + r"(?![\w:.-])", text):
        return True
    shorthand = re.match(r"(npm|pnpm|yarn|bun) run (test|start)$", command["run"])
    return bool(shorthand) and bool(re.search(rf"\b{shorthand.group(1)} {shorthand.group(2)}(?![\w:.-])", text))


def runs_hook_job(job, text):
    """True when CI runs the whole hook, or names the job, with or without a -selected/-full style suffix.

    Only hyphenated names count by name alone, because single words such as `lint` or `test` appear in any CI file."""
    if re.search(rf"\b(lefthook run|pre-commit run --hook-stage) {re.escape(job['hook'])}(?![\w-])", text):
        return True
    if job["hook"] == "pre-commit" and re.search(r"\bpre-commit run(?! --hook-stage)\b|pre-commit/action@", text):
        return True
    names = {n for n in (job["name"], re.sub(r"-(selected|full|fast|all|changed)$", "", job["name"])) if "-" in n}
    return any(re.search(rf"(?<![\w.-]){re.escape(n)}(?![\w.-])", text) for n in names)


def ci_entries(root, files, commands, jobs):
    entries = []
    for pattern, provider in CI_PATTERNS:
        for rel in match(files, [pattern]):
            text = read(root, rel) or ""
            mentions = sorted({c["run"] for c in commands if mentioned(c, text)})
            hook_jobs_run = sorted({f"{j['hook']}:{j['name']}" for j in jobs if runs_hook_job(j, text)})
            entries.append({"provider": provider, "path": rel, "mentions": mentions, "hook_jobs": hook_jobs_run})
    return entries


def workspace_globs(root):
    globs = []
    pkg = read_json(root, "package.json")
    if isinstance(pkg, dict):
        spaces = pkg.get("workspaces")
        if isinstance(spaces, dict):
            spaces = spaces.get("packages")
        if isinstance(spaces, list):
            globs += [str(s) for s in spaces]
    text = read(root, "pnpm-workspace.yaml")
    if text:
        in_packages = False
        for line in text.splitlines():
            if re.match(r"^packages\s*:", line):
                in_packages = True
                continue
            if in_packages:
                item = re.match(r"^\s*-\s*['\"]?([^'\"#]+?)['\"]?\s*$", line)
                if item:
                    globs.append(item.group(1))
                elif line.strip() and not line.startswith((" ", "\t")):
                    in_packages = False
    pyproject = read(root, "pyproject.toml") or ""
    uv = re.search(r"^\[tool\.uv\.workspace\](?:(?!^\[)[\s\S])*?^members\s*=\s*\[([^\]]*)\]", pyproject, re.M)
    if uv:
        globs += re.findall(r"['\"]([^'\"]+)['\"]", uv.group(1))
    return [g for g in globs if not g.startswith("!")]


MANIFESTS = ("package.json", "pyproject.toml", "requirements.txt", "go.mod", "Cargo.toml", "Gemfile", "Dockerfile",
             "pom.xml", "build.gradle", "build.gradle.kts", "composer.json", "mix.exs")
# A folder holding only these has nothing to build or run, such as database init scripts or a compose file.
DATA_EXTENSIONS = (".sql", ".md", ".txt", ".conf", ".cfg", ".ini", ".yml", ".yaml", ".json", ".toml", ".csv", ".sh")
# Top-level directories that hold deployable units by convention, even without a workspace file.
APP_DIRS = ("apps", "services")
PACKAGE_DIRS = ("packages", "libs")


def workspace_dirs(root, files):
    """Package directories from JS and uv workspace globs, plus apps/* and services/* by convention."""
    dirs = set()
    for pattern in workspace_globs(root):
        for path in glob.glob(os.path.join(root, pattern)):
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if rel not in (".", "..") and not rel.startswith("../") and os.path.isdir(path):
                dirs.add(rel)
    for f in files:
        parts = f.split("/")
        if len(parts) >= 3 and parts[0] in APP_DIRS:
            dirs.add("/".join(parts[:2]))
        elif len(parts) == 3 and parts[0] in PACKAGE_DIRS and parts[2] in MANIFESTS:
            dirs.add("/".join(parts[:2]))
    # A package one level inside another, such as a uv member at apps/airflow/dags, belongs to the outer one's
    # scope, whose manifests list it. Deeper packages keep their own entry, because the outer one cannot see them.
    return sorted(d for d in dirs if not any(d.startswith(o + "/") and d.count("/") - o.count("/") == 1 for o in dirs))


def apps(root, files, manager, root_commands):
    root_by_role = {}
    for c in root_commands:
        if c["role"] and c["source"] == "package.json":
            root_by_role.setdefault(c["role"], c.get("body", ""))
    result = []
    for rel in workspace_dirs(root, files):
        manifests = sorted(f[len(rel) + 1:] for f in files if f.startswith(rel + "/")
                           and f.count("/") - rel.count("/") <= 2 and os.path.basename(f) in MANIFESTS)
        if not manifests and rel.split("/")[0] not in APP_DIRS:
            continue
        lockfiles = sorted(f[len(rel) + 1:] for f in files if f.startswith(rel + "/") and os.path.basename(f) in LOCKFILES)
        own_manager = next((LOCKFILES[os.path.basename(f)] for f in lockfiles if "/" not in f), manager)
        has_pkg = os.path.isfile(os.path.join(root, rel, "package.json"))
        scripts = package_scripts(root, f"{rel}/package.json", own_manager) if has_pkg else []
        names = {s["name"] for s in scripts}
        runnable = bool(names & {"dev", "start", "serve", "preview"}) or bool(match(files, [f"{rel}/Dockerfile*"])) \
            or rel.split("/")[0] in APP_DIRS
        own = []
        for s in scripts:
            if s["role"] not in ("test", "lint", "typecheck"):
                continue
            root_body = root_by_role.get(s["role"])
            first = (s["body"].split() or [""])[0]
            if root_body is None or (not DELEGATING_RE.search(root_body) and first not in root_body):
                own.append(s["name"])
        inside = [f for f in files if f.startswith(rel + "/")]
        data_only = all(os.path.basename(f).lower().endswith(DATA_EXTENSIONS) for f in inside)
        kind = "other" if not manifests and data_only else "app" if runnable else "library"
        result.append({"path": rel, "kind": kind, "manifests": manifests,
                       "lockfiles": lockfiles, "scripts": sorted(names), "own_tooling": sorted(set(own))})
    return result


def survey(root):
    root = os.path.abspath(root)
    toplevel = git(root, "rev-parse", "--show-toplevel")
    is_git_root = toplevel is not None and os.path.realpath(toplevel) == os.path.realpath(root)
    files = list_files(root, is_git_root)
    # Lockfiles anywhere count: a polyglot monorepo may keep pnpm-lock.yaml only under apps/web.
    managers = sorted({LOCKFILES[os.path.basename(f)] for f in files if os.path.basename(f) in LOCKFILES})
    root_managers = {m for f, m in LOCKFILES.items() if f in files}
    manager = next((m for m in ("pnpm", "yarn", "bun", "npm") if m in root_managers), None)

    commands = package_scripts(root, "package.json", manager) if "package.json" in files else []
    for rel, tool in (("Makefile", "make"), ("makefile", "make"), ("justfile", "just"), ("Justfile", "just")):
        if rel in files:
            commands += make_targets(root, rel, tool)
    pyproject = read(root, "pyproject.toml") or ""
    python_tools = sorted(set(re.findall(r"^\[tool\.([A-Za-z0-9_-]+)", pyproject, re.M)))
    if "Taskfile.yml" in files or "Taskfile.yaml" in files:
        commands.append({"source": "Taskfile.yml", "name": "*", "run": "task --list", "role": None})

    test_files = [f for f in files if TEST_FILE_RE.search(f)]
    frameworks = sorted({name for pattern, name in TEST_CONFIGS if match(files, [pattern])} |
                        ({"pytest"} if "pytest" in python_tools else set()))
    env_files = [f for f in files if re.search(r"(^|/)\.env(\.[^/]+)?$", f) and not re.search(r"example|sample|template|dist", f)]
    gitignore = read(root, ".gitignore") or ""
    tracker = None
    config = read_json(root, ".nthplusio-skills/config.json")
    if isinstance(config, dict):
        section = as_dict(config.get("sections")).get("tracker")
        tracker = sorted(section.keys()) if isinstance(section, dict) else None
    record = read_json(root, ".nthplusio-skills/agent-readiness.json")
    remote = git(root, "remote", "get-url", "origin") if is_git_root else None
    if remote:
        remote = re.sub(r"//[^@/]+@", "//", remote)

    hook_info = hooks(root, files, is_git_root)
    return {
        "schema_version": 1,
        "root": root,
        "git": {
            "is_repository_root": is_git_root,
            "revision": git(root, "rev-parse", "HEAD") if is_git_root else None,
            "branch": git(root, "rev-parse", "--abbrev-ref", "HEAD") if is_git_root else None,
            "dirty": bool(git(root, "status", "--porcelain")) if is_git_root else None,
            "remote": remote,
        },
        "file_count": len(files),
        "instructions": instruction_files(root, files),
        "agents": detect_agents(root, files, is_git_root),
        "project_skills": project_skills(files),
        "package_managers": managers,
        "commands": [{k: v for k, v in c.items() if k != "body"} for c in commands],
        "python_tools": python_tools,
        "hooks": hook_info,
        "ci": ci_entries(root, files, commands, hook_info["jobs"]),
        "tests": {"frameworks": frameworks, "test_files": len(test_files),
                  "e2e": bool({"playwright", "cypress"} & set(frameworks)) or bool(match(files, ["e2e/*", "*/e2e/*"]))},
        "environment": {
            "setup_scripts": match(files, SETUP_PATTERNS),
            "devcontainer": match(files, [".devcontainer/*", ".devcontainer.json"]),
            "env_templates": [f for f in files if os.path.basename(f) in ENV_TEMPLATES],
            "version_pins": [f for f in VERSION_PINS if f in files],
            "containers": match(files, ["Dockerfile*", "docker-compose*.yml", "docker-compose*.yaml", "compose.yml", "compose.yaml"]),
        },
        "secrets": {"env_files_present": env_files, "gitignore_mentions_env": bool(re.search(r"(^|/)\.env", gitignore, re.M))},
        "templates": {"pull_request": match(files, PR_TEMPLATES), "issue": match(files, ISSUE_TEMPLATES)},
        "docs": {"readme": next((f for f in files if f.lower() in ("readme.md", "readme", "readme.rst")), None),
                 "docs_markdown_files": len(match(files, ["docs/*.md", "docs/*/*.md", "docs/*/*/*.md"]))},
        "tracker_config_keys": tracker,
        "readiness_record": {"path": ".nthplusio-skills/agent-readiness.json", "revision": record.get("revision")}
        if isinstance(record, dict) else None,
        "apps": apps(root, files, manager, commands),
        "not_observed": ["branch protection and required checks", "repository secrets and environments",
                         "tracker contents", "agent settings outside the repository (user or workspace level)"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="repository root to survey (default: current directory)")
    args = parser.parse_args()
    if not os.path.isdir(args.root):
        print(f"survey: {args.root} is not a directory", file=sys.stderr)
        return 2
    json.dump(survey(args.root), sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
