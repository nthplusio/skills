#!/usr/bin/env python3
"""Block destructive commands and secret-file access for any coding agent.

Copy this file into the target repository (for example `scripts/agent-guard.py`)
and point each agent's pre-tool hook at it. It reads the hook's JSON payload on
stdin, or `--json PAYLOAD`, and understands the payload shapes of Claude Code,
Codex, Gemini CLI and Copilot (`tool_input`), Cursor (`command`, `file_path`)
and Copilot camelCase (`toolArgs`). Plain text on stdin is treated as a command.

Allowed: exit 0 with no output (`--cursor` prints an allow decision). Blocked: exit 2 with the reason and the fix on
stderr, which Claude Code, Codex, Gemini CLI and Cursor treat as a deny.
`--cursor` and `--copilot` instead print the JSON decision those products read
on stdout and exit 0, because Copilot treats exit 2 as a warning and runs the
tool anyway.

Edit BLOCKED_COMMANDS, SECRET_FILE and PROTECTED_BRANCHES to change the policy;
the adapters never hold rules of their own.
"""

import fnmatch
import json
import os
import re
import shlex
import sys

PROTECTED_BRANCHES = ("main", "master")

# (pattern over one normalized command segment, reason and fix shown to the agent)
BLOCKED_COMMANDS = [
    (r"^git push\b.*(\s--force(\s|$)|\s-[a-zA-Z]*f[a-zA-Z]*(\s|$)|\s\+\S)",
     "force-push rewrites shared history; use --force-with-lease on your own branch"),
    (r"^git push\b(?=.*\s--force-with-lease\b)(?=.*\s(\S*:)?(refs/heads/)?(%s)(\s|$))" % "|".join(PROTECTED_BRANCHES),
     "force-push to a protected branch; open a pull request instead"),
    (r"^git reset\b.*--hard\b", "git reset --hard discards work; use git stash or git restore <file>"),
    (r"^git clean\b.*\s-[a-zA-Z]*f", "git clean -f deletes untracked files; delete named files instead"),
    (r"^git checkout\b.*\s(--\s+)?\.$", "discards every local change; restore named files instead"),
    (r"^git restore\b(?!(?=.*\s(--staged|-S)\b)(?!.*\s(--worktree|-W)\b)).*\s(--\s+)?\.$",
     "discards every local change; restore named files instead"),
    (r"^git push\b.*(\s(--delete|-[a-zA-Z]*d[a-zA-Z]*|--mirror|--prune)(\s|$)|\s:[\w./-]+(\s|$))",
     "deleting remote branches needs the owner; ask first"),
    (r"^git branch\b.*\s-[a-zA-Z]*D\b", "git branch -D deletes unmerged work; use git branch -d"),
    (r"^git branch\b(?=.*\s(--delete|-[a-zA-Z]*d[a-zA-Z]*)(\s|$))(?=.*\s(--force|-[a-zA-Z]*f[a-zA-Z]*)(\s|$))",
     "git branch --delete --force deletes unmerged work; use git branch -d"),
    (r"^dropdb\b", "dropping a database needs the owner; ask first"),
    (r"\bprisma migrate reset\b", "prisma migrate reset drops the database; ask the owner first"),
]
# Checked against the whole command line, because SQL often arrives through a pipe or inside quotes.
DB_CLIENT = re.compile(r"\b(psql|mysql|mariadb|sqlite3|mongosh|cockroach|clickhouse-client|duckdb)\b")
DB_DROP = re.compile(r"(?i)\bdrop\s+(database|schema)\b")
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
GIT_OPTION_WITH_VALUE = re.compile(r"^git (-C|-c|--git-dir|--work-tree|--namespace|--exec-path) +\S+ +")
GIT_FLAG = re.compile(r"^git (--[a-z-]+(=\S+)?|-[pP]) +")

SECRET_FILE = re.compile(r"(^|/)(\.env(\.[^/]*)?|[^/]*\.pem|id_(rsa|ed25519|ecdsa)|\.netrc)$")
SECRET_SAMPLES = (".env", ".env.local", "server.pem", "id_rsa", "id_ed25519", ".netrc")
SECRET_TEMPLATE = re.compile(r"\.(example|sample|template|dist)$")
# Commands that print a file's contents into the agent's context. Copying a template
# to .env, or sourcing .env to run the app, stays allowed.
READERS = {"cat", "less", "more", "head", "tail", "grep", "rg", "ag", "base64", "xxd", "od", "strings",
           "bat", "nl", "sed", "awk", "jq"}
SCRATCH_ROOTS = ("/tmp", os.environ.get("TMPDIR", "/tmp"))
PATH_KEYS = ("file_path", "path", "filePath", "notebook_path", "target_file", "absolute_path", "glob")


def is_secret(path):
    if SECRET_FILE.search(path):
        return not SECRET_TEMPLATE.search(path)
    # A glob such as `.env*` or `*.pem` that would match a secret file; a bare `*` would not.
    pattern = path.rsplit("/", 1)[-1]
    return bool(re.search(r"[*?[]", pattern)) and pattern.strip("*.") != "" \
        and any(fnmatch.fnmatchcase(name, pattern) for name in SECRET_SAMPLES)


NAIVE_SPLIT = re.compile(r"\|\||&&|[|;&\n()]|`|\$\(")


def split_simple(command):
    """Split at pipes, separators and subshells outside quotes, and at every `$(` and backtick.

    A commit message such as "fix (see git reset --hard)" stays inside its `git commit` command. A heredoc,
    a comment or an unclosed quote can fool a quote-aware scan into hiding a command, so those fall back to
    splitting everywhere, which may block a harmless command but never allows a hidden one."""
    if re.search(r"\bcase\b", command) and ("$(" in command or "`" in command):
        return NAIVE_SPLIT.split(command)  # a case pattern's `)` would close the substitution early
    parts, current, quote, stack, i = [], "", None, [], 0
    while i < len(command):
        char, pair = command[i], command[i:i + 2]
        if quote == "'":
            current += char
            quote = None if char == "'" else quote
        elif char == "\\":
            current += pair
            i += 1
        elif pair == "$(" or (char == "`" and not (stack and stack[-1][0] == "`")):
            parts.append(current)
            current = ""
            stack.append((char, quote))  # the substitution starts unquoted; restore the quote when it ends
            quote = None
            i += 1 if pair == "$(" else 0
        elif quote is None and stack and (char, stack[-1][0]) in ((")", "$"), ("`", "`")):
            parts.append(current)
            current = ""
            quote = stack.pop()[1]
        elif quote == '"':
            current += char
            quote = None if char == '"' else quote
        elif char in "'\"":
            current += char
            quote = char
        elif pair == "<<" or (char == "#" and (not current or current[-1].isspace())):
            return NAIVE_SPLIT.split(command)
        elif pair in ("||", "&&"):
            parts.append(current)
            current = ""
            i += 1
        elif char in "|;&\n()":
            parts.append(current)
            current = ""
        else:
            current += char
        i += 1
    return NAIVE_SPLIT.split(command) if quote or stack else parts + [current]


def segments(command):
    """Split a shell command into simple commands at pipes, separators and subshells."""
    for part in split_simple(command):
        normalized = normalize(part)
        if normalized:
            yield normalized
            try:  # `git 'reset' --hard` and `git -C "my dir" reset --hard` once quotes are removed
                unquoted = normalize(" ".join(w if " " not in w else "_" for w in shlex.split(part)))
            except ValueError:
                unquoted = normalized
            if unquoted and unquoted != normalized:
                yield unquoted


def normalize(part):
    part = re.sub(r"^\s*((sudo( -\S+( [a-z_][\w-]*(?= ))?)*|env|command|exec|nohup|time)\s+|\w+=\S*\s+)*", "",
                  part).strip()
    part = re.sub(r"\s+", " ", re.sub(r"^\S*/git\b", "git", part))
    while True:  # `git -C dir reset --hard` is still `git reset --hard`
        shorter = GIT_FLAG.sub("git ", GIT_OPTION_WITH_VALUE.sub("git ", part))
        if shorter == part:
            return part
        part = shorter


def check_rm(segment, cwd):
    words = segment.split(" ")
    if words[0] != "rm" or not any(re.match(r"^-[a-zA-Z]*[rR]", w) or w == "--recursive" for w in words[1:]):
        return None
    for target in (w for w in words[1:] if not w.startswith("-")):
        expanded = os.path.expanduser(os.path.expandvars(target.strip("'\"")))
        full = os.path.realpath(os.path.join(cwd, expanded))
        inside = lambda root: full.startswith(os.path.realpath(root).rstrip(os.sep) + os.sep)
        if target in ("/", "*", "~") or not any(inside(root) for root in (cwd, *SCRATCH_ROOTS)):
            return f"rm -r on {target} reaches outside the working directory; delete named paths inside it"
    return None


def check_command(command, cwd):
    overwrite = next((m.group(1) for m in re.finditer(r"(?<![>&0-9])>\|?\s*([^\s;&|>]+)", command)
                      if is_secret(m.group(1).strip("'\""))), None)
    if overwrite:
        return f"{overwrite} holds secrets that Git cannot restore; ask the owner before overwriting it"
    if DB_CLIENT.search(command) and DB_DROP.search(command):
        return "dropping a database or schema needs the owner; ask first"
    for segment in segments(command):
        for pattern, reason in BLOCKED_COMMANDS:
            if re.search(pattern, segment):
                return reason
        reason = check_rm(segment, cwd)
        if reason:
            return reason
        try:
            words = shlex.split(segment)
        except ValueError:
            words = segment.split(" ")
        if words and os.path.basename(words[0]) in SHELLS:
            script = next((words[i + 1] for i, w in enumerate(words[:-1]) if re.match(r"^-[a-z]*c$", w)), None)
            reason = check_command(script, cwd) if script else None
            if reason:
                return reason
        if words and os.path.basename(words[0]) in ("rm", "shred", "truncate", "unlink", "mv"):
            secret = next((w for w in words[1:] if is_secret(w)), None)
            if secret:
                return f"{secret} holds secrets that Git cannot restore; ask the owner before removing it"
        if words and os.path.basename(words[0]) in READERS:
            # `--glob=*.pem` names the files to read; `--glob '!*.pem'` excludes them.
            values = (re.sub(r"^--i?glob=|^-g", "", w) for w in words[1:])
            secret = next((v for v in values if is_secret(v) and not v.startswith("!")), None)
            if secret:
                return f"{secret} holds secrets; read the .env.example template or ask the owner for the value"
    return None


def extract(payload):
    """Return (command, paths) from any supported hook payload."""
    if not isinstance(payload, dict):
        return (payload if isinstance(payload, str) else ""), []
    inputs = [payload]
    for key in ("tool_input", "toolArgs", "input", "args"):
        value = payload.get(key)
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                value = {"command": value}
        if isinstance(value, dict):
            inputs.append(value)
    command = next((i["command"] for i in inputs if isinstance(i.get("command"), str)), "")
    paths = [i[k] for i in inputs for k in PATH_KEYS if isinstance(i.get(k), str)]
    return command, paths


def decide(payload, cwd):
    command, paths = extract(payload)
    for path in paths:
        if is_secret(path):
            return f"{path} holds secrets; read the .env.example template or ask the owner for the value"
    return check_command(command, cwd) if command else None


def main(argv):
    cursor, copilot = "--cursor" in argv, "--copilot" in argv
    raw = argv[argv.index("--json") + 1] if "--json" in argv else sys.stdin.read()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = raw.strip()
    cwd = payload.get("cwd") if isinstance(payload, dict) and isinstance(payload.get("cwd"), str) else os.getcwd()
    reason = decide(payload, cwd)
    if cursor:
        decision = {"permission": "deny", "user_message": reason, "agent_message": reason} if reason \
            else {"permission": "allow"}
        print(json.dumps(decision))
        return 0
    if copilot:
        if reason:
            print(json.dumps({"permissionDecision": "deny", "permissionDecisionReason": reason}))
        return 0
    if reason:
        print(f"agent-guard: blocked: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
