"""Recognize ordinary lead work, not arbitrary shell programs. This is a workflow check, not a sandbox."""

from pathlib import Path
import re
import shlex


READ = {"cat", "head", "tail", "less", "ls", "pwd", "stat", "file", "wc", "du", "df", "nl", "cut", "uniq",
        "grep", "egrep", "diff", "cmp", "jq", "tree", "realpath", "readlink", "basename", "dirname", "which",
        "echo", "printf", "test", "[", "true", "false", "set", "cd", "export", "nproc", "uname", "uptime"}
GIT = {"status", "diff", "show", "log", "rev-parse", "rev-list", "ls-files", "ls-tree", "cat-file", "blame",
       "grep", "merge-base", "show-ref", "describe", "name-rev", "shortlog", "range-diff", "fetch", "merge"}
RECORDER = {"run.py", "quality.py", "decisions.py", "recover.py", "intake.py"}
EXPANSION = re.compile(r"(?<!\0)[$*?\[~{]")


def coordination_file(root, path):
    import decisions
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        return False
    name = target.relative_to(root).as_posix()
    if re.fullmatch(r"\.orchestrate/[^/]+/plan\.json|docs/plans/[^/]+\.md", name):
        return True
    try:
        ledger = decisions.workspace_path(root)
    except decisions.Refusal:
        return False
    return target == ledger or (target.is_relative_to(ledger.with_suffix("")) and target.suffix == ".md")


def coordination_git(args, root, cwd):
    """Explicit paths commit only those files, even with unrelated changes staged."""
    verb, *paths = args
    if not cwd.is_relative_to(root) or any(EXPANSION.search(arg) for arg in args):
        return False
    message = False
    while paths and paths[0].startswith("-"):
        flag = paths.pop(0)
        if flag == "--":
            break
        if flag == "--quiet" or (verb == "add" and (flag == "--force" or re.fullmatch(r"-[qf]+", flag))):
            continue
        if verb != "commit":
            return False
        if flag == "--only" or re.fullmatch(r"-[qo]+", flag):
            continue
        if (flag == "--message" or re.fullmatch(r"-[qo]*m", flag)) and paths:
            paths.pop(0)
        elif not flag.startswith("--message="):
            return False
        message = True
    if not paths or (verb == "commit" and not message):
        return False
    for path in paths:
        target = cwd / path
        if (not re.fullmatch(r"[\w./ ][\w./ @-]*", path) or target.is_dir() or target.is_symlink()
                or not coordination_file(root, target)):
            return False
    return True


def handoff_bundle(args, root, cwd):
    """One literal output inside the private handoff directory, a tip and optional exclusions."""
    if len(args) < 2 or not cwd.is_relative_to(root):
        return False
    output, tip, *bases = args
    path = cwd / output
    ref = r"[\w][\w./-]*"
    return (re.fullmatch(r"[\w./-]+", output) is not None and root / ".amp/in" in path.parents
            and path.resolve() == path and not path.is_dir() and re.fullmatch(ref, tip) is not None
            and all(re.fullmatch(r"\^" + ref, base) for base in bases))


def simple(words, root, cwd):
    git_override = False
    while words and (words[0] in ("env", "command", "exec", "do") or re.match(r"^[A-Za-z_]\w*=", words[0])):
        git_override |= words[0].startswith("GIT_")
        words = words[1:]
    if not words:
        return True
    name, args = Path(words[0]).name, words[1:]
    if name == "for":
        return args[1:2] == ["in"]
    if name == "done":
        return not args
    if name in READ:
        return True
    if name in ("sh", "bash", "zsh") and len(args) == 2 and args[0] in ("-c", "-lc"):
        # The outer shell must pass a literal script. Recheck expansions at the inner quoting level.
        return not EXPANSION.search(args[1]) and shell(args[1].replace("\0", ""), root, cwd)
    if name == "rg":
        return not any(a.startswith("--pre") for a in args)
    if name == "find":
        return not any(a.startswith(("-exec", "-ok", "-delete", "-fprint", "-fls")) for a in args)
    if name == "sort":
        return not any(a.startswith(("-o", "--output", "--compress-program")) for a in args)
    if name == "sed":
        return not any(re.match(r"^(-[a-zA-Z]*i|--in-place)", a) or re.search(r"(?:^|[; ])(?:\d+)?[we]\s", a)
                       for a in args)
    if name == "git":
        while len(args) >= 2 and args[0] == "-C":
            git_override |= bool(EXPANSION.search(args[1]))
            cwd = (cwd / args[1]).resolve()
            args = args[2:]
        if args and args[0] in ("add", "commit"):
            return not git_override and coordination_git(args, root, cwd)
        if args[:2] == ["bundle", "create"]:
            return not git_override and handoff_bundle(args[2:], root, cwd)
        while args and args[0].startswith("-"):
            args = args[2 if args[0] in ("-C", "--git-dir", "--work-tree") else 1:]
        return bool(args and (args[0] in GIT or args[:2] in (["bundle", "verify"], ["bundle", "list-heads"])
                              or (args[0] == "branch" and all(a.startswith("-") for a in args[1:])))
                    and not any(a.startswith(("--output", "--exec-path", "--upload-pack")) for a in args))
    if name in ("npm", "pnpm", "yarn", "bun"):
        scripts = [a for a in args if a not in ("run", "-s", "--silent")]
        return bool(scripts and re.fullmatch(r"(?:verify|validate|test|check|lint|typecheck)(?::[\w-]+)?", scripts[0]))
    if name in ("pytest", "py.test") or (name in ("go", "cargo") and args[:1] == ["test"]):
        return True
    if name == "node":
        return args[:1] == ["--test"]
    program = words[0]
    if re.fullmatch(r"python(?:3(?:\.\d+)?)?", name):
        while args and args[0] in ("-B", "-u", "-I", "-E", "-s", "-S", "-O"):
            args = args[1:]
        if args[:1] == ["-m"]:
            return args[1:2] in (["unittest"], ["pytest"])
        if not args:
            return False
        program, *args = args
    if re.fullmatch(r"\$\{?\w+\}?", program):
        return bool(re.fullmatch(r"\$\{?(?:runner|run|quality|recover|decisions|intake|recorder)(?:_py)?\}?", program, re.I)
                    or args and args[0] in {"resume", "next", "sync", "route", "record", "intake-sync", "pending",
                                         "observe", "reconcile", "review-decisions", "link-ruling", "continuation-check",
                                         "brief", "freeze", "import", "binding", "check", "amp-sources"})
    script = Path(program)
    return script.name in RECORDER and (not script.is_absolute() or script.parent.resolve() == Path(__file__).parent
                                        or re.search(r"/orchestrating-work(?:@[^/]+)?/scripts/", program) is not None)


def mark_literals(match):
    """Preserve quoting through shlex with a byte that cannot occur in shell argv."""
    word = match[0]
    if word.startswith("'"):
        return EXPANSION.sub(lambda m: "\0" + m[0], word)
    if word.startswith('"'):
        return re.sub(r"[*?\[~{]", lambda m: "\0" + m[0], word)
    return word


def shell(command, root, cwd):
    # Quoted owner words can themselves describe shell commands. Never treat a literal as a substitution.
    command = re.sub(r"(--(?:text|reason|question|ruling)\s+)'[^']*'", r"\1LITERAL", command)
    command = re.sub(r"(?m)^[ \t]*#.*$", "", command)
    # A local helper like t(){ python3 -B "$run" next "$ws" | jq -r .token; } must itself be safe.
    for helper in re.finditer(r"(?:^|[;\n])\s*(\w+)\s*\(\s*\)\s*\{\s*([^{}]+?)[;\n]\s*\}", command):
        if not shell(helper[2], root, cwd):
            return False
        command = command.replace(helper[0], ";").replace(f"$({helper[1]})", "$TOKEN")
    # Check nested token lookups separately, including inside quoted --seen arguments.
    while "$(" in command:
        sub = re.search(r"\$\(([^()]*)\)", command)
        if not sub or not shell(sub[1], root, cwd):
            return False
        command = command[:sub.start()] + "$TOKEN" + command[sub.end():]
    if "`" in command:
        return False
    command = re.sub(r"""\\.|"(?:\\.|[^"\\])*"|'[^']*'""", mark_literals, command.replace("\\\n", ""))
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";|&<>()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    words = []
    try:
        for token in lexer:
            if re.fullmatch(r"[;&|\n]+", token):
                if not simple(words, root, cwd):
                    return False
                if words[:1] == ["cd"] and len(words) == 2:
                    cwd = (cwd / words[1]).resolve()
                words = []
            elif token in (">", ">>", "&>", ">&"):
                target = next(lexer, "")
                receipt = (any((Path(program).name in RECORDER or program.startswith("$"))
                               and verb in ("next", "resume", "brief", "status", "continuation-check")
                               for program, verb in zip(words, words[1:]))
                           and (target.endswith((".json", ".md")) or target.startswith("$")))
                if (target != "/dev/null" and not (token == ">&" and target in ("1", "2"))
                        and not receipt and not coordination_file(root, cwd / target)):
                    return False
            elif token != "<" and re.fullmatch(r"[<>()&|;\n]+", token):
                return False
            else:
                words.append(token)
        return simple(words, root, cwd)
    except (ValueError, RecursionError):
        return False


def allowed(root, tool):
    if "command" in tool:
        return shell(tool["command"], root, (root / tool.get("cwd", ".")).resolve())
    paths = tool.get("paths", [])
    return bool(paths) and all(coordination_file(root, path) for path in paths)


def rejection(run, key):
    cli = shlex.join(["python3", "-B", str(Path(__file__).with_name("run.py"))])
    workspace = shlex.quote(str(run.workspace))
    writer = shlex.quote(run.lead["handle"])
    return (f"Request {key} is pending. Run resume, set request={key} on a pending worker in {workspace}/plan.json, "
            "sync, and record its directive if the author is verified. Set task to that worker's name, then run:\n"
            f'{cli} route {workspace} --role lead --request {key} --disposition attach --link "$task" '
            f'--reason "Assign to $task" --writer {writer} --seen "$({cli} next {workspace} | jq -r .token)"\n'
            "For a question, authorized lead action or blocker, use status, clarification, lead or hold with a reason.")
