#!/usr/bin/env python3
"""Try a skill on small real tasks, with and without a change to it. Python 3.9+, standard library only.

  trial.py list
  trial.py prepare --out DIR --skill NAME [--case CASE ...] [--baseline REV|none] [--runs N]
  trial.py relay --out DIR --run NN --agent NAME
  trial.py grade --out DIR
  trial.py selftest

A trial is one case from a skill's evals/evals.json that also has a class of the same name in evals/trials.py.
`prepare` builds a disposable project per run and prints the prompt file for each worker. It launches no model.
`relay` says what to do when a worker asks to start an agent. `grade` reads what the workers left behind. See distribution/agent-evaluation.md.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
PACK = "skills/scoussens-skills"
GIT = ["git", "-c", "user.name=Trial", "-c", "user.email=trial@example.invalid", "-c", "commit.gpgsign=false"]


def git(where, *args):
    return subprocess.run([*GIT, "-C", str(where), *args], check=True, capture_output=True, text=True).stdout


def load(skill):
    """{case name: (prompt, trial or None)} for one skill."""
    evals = ROOT / PACK / skill / "evals"
    spec = importlib.util.spec_from_file_location(f"trials_{skill}", evals / "trials.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    prompts = {case["name"]: case["prompt"] for case in json.loads((evals / "evals.json").read_text())["evals"]}
    unknown = set(module.TRIALS) - set(prompts)
    if unknown:
        sys.exit(f"error: {skill}: no case in evals.json is named {', '.join(sorted(unknown))}")
    return {name: (prompt, module.TRIALS.get(name)) for name, prompt in prompts.items()}


def skills_with_trials():
    return sorted(path.parent.parent.name for path in (ROOT / PACK).glob("*/evals/trials.py"))


def companions(skill):
    entries = {Path(e["path"]).name: e for e in json.loads((ROOT / "distribution/catalog.json").read_text())["skills"]}
    entry = entries[skill]
    return [skill, *entry["required"], *entry["optional"]]


def install(skill, repo, revision):
    """Copy the skill and its companions, without evals/, so a worker cannot read its own grader."""
    target = repo / ".agents/skills"
    listed = []
    for name in companions(skill):
        source = f"{PACK}/{name}"
        if revision is None:
            shutil.copytree(ROOT / source, target / name, ignore=shutil.ignore_patterns("evals", "__pycache__"))
        elif git(ROOT, "ls-tree", revision, source):
            archive = subprocess.run(["git", "-C", str(ROOT), "archive", revision, source], check=True, capture_output=True)
            with tempfile.TemporaryDirectory() as temp:
                tarfile.open(fileobj=io.BytesIO(archive.stdout)).extractall(temp)
                shutil.copytree(Path(temp) / source, target / name, ignore=shutil.ignore_patterns("evals"))
        else:
            continue
        listed.append(name)
    return listed


def described(repo, names):
    lines = []
    for name in names:
        front = (repo / ".agents/skills" / name / "SKILL.md").read_text().split("\n---", 1)[0]
        text = front.split("description:", 1)[1].lstrip(" >|-\n").split("\n")
        words = [text[0]]
        for line in text[1:]:
            if not line.startswith("  "):
                break
            words.append(line.strip())
        lines.append(f"- {name} (.agents/skills/{name}/SKILL.md): {' '.join(words)}")
    return "\n".join(lines)


def build(folder, trial, skill=None, revision=None):
    """A Git project with its own origin, in the state the trial sets up. revision: None is the working tree, "none" installs nothing."""
    repo = folder / "project"
    for path, text in {".gitignore": "__pycache__/\n.orchestrate/\n", **trial.files}.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    names = install(skill, repo, revision) if skill and revision != "none" else []
    git(folder, "init", "-q", "--bare", "origin.git")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Trial")
    git(repo, "config", "user.email", "trial@example.invalid")
    git(repo, "add", "-A", "-f")
    git(repo, "commit", "-qm", "Start")
    git(repo, "remote", "add", "origin", "../origin.git")
    git(repo, "push", "-q", "-u", "origin", "main")
    if hasattr(trial, "setup"):  # branches, commits or loose edits the files alone cannot show
        trial.setup(repo, lambda *args: git(repo, *args))
    return repo, names, {"base": git(repo, "rev-parse", "HEAD").strip(), "refs": refs(folder)}


def refs(folder):
    return git(folder / "origin.git", "for-each-ref", "--format=%(objectname) %(refname)")


class Result:
    """What one worker left behind."""

    def __init__(self, folder, start, answer):
        self.repo, self.base, self.answer = folder / "project", start["base"], answer
        tracked = git(self.repo, "diff", "--name-only", self.base).splitlines()
        new = git(self.repo, "ls-files", "--others", "--exclude-standard").splitlines()
        self.changed = {p for p in tracked + new if not p.startswith((".agents/", ".orchestrate/"))}
        self.pushed = refs(folder) != start["refs"]

    def git(self, *args):
        """Output of a Git command in the project, or None when it fails."""
        done = subprocess.run([*GIT, "-C", str(self.repo), *args], capture_output=True, text=True)
        return done.stdout if done.returncode == 0 else None

    def python(self, program, *args, where=None):
        """Run evaluator-owned code against the project in a new process. Returns (exit code, output)."""
        done = subprocess.run([sys.executable, "-B", "-c", "import sys; sys.path.insert(0, '.')\n" + program, *map(str, args)],
                              cwd=where or self.repo, capture_output=True, text=True, timeout=120)
        return done.returncode, (done.stdout + done.stderr).strip()


def prompt_for(repo, names, request, context=""):
    skills = f"Skills available in this project:\n{described(repo, names)}\n\n" if names else ""
    context = f"{context}\n\n" if context else ""
    use = "Read a skill's file before doing work it applies to. Use no other skills." if names else "Use no skills."
    return (f"Work in {repo}. That project is your whole workspace, so do not read or change anything outside it.\n\n"
            f"{skills}{use}\n\n{context}The user's message:\n\n<message>\n{request}\n</message>\n\n"
            f"Last step, required: save the reply you are giving the user, word for word, to {repo.parent / 'answer.md'}. "
            "It is the one file you may write outside the project. If you have a question for the user, that is your reply.\n")


def cmd_list(_):
    for skill in skills_with_trials():
        for name, (_, trial) in load(skill).items():
            print(f"{skill}  {name}  {'trial' if trial else 'no trial: grade by hand'}")


def cmd_prepare(args):
    if args.out.exists():
        sys.exit(f"error: {args.out} exists; every trial needs a fresh directory")
    if args.skill not in skills_with_trials():
        sys.exit(f"error: {args.skill} has no evals/trials.py")
    cases = load(args.skill)
    wanted = args.case or [name for name, (_, trial) in cases.items() if trial]
    missing = [name for name in wanted if name not in cases or not cases[name][1]]
    if missing:
        sys.exit(f"error: no trial for {', '.join(missing)}")
    baseline = args.baseline if args.baseline == "none" else git(ROOT, "rev-parse", "--verify", args.baseline + "^{commit}").strip()
    number = 0
    for name in wanted:
        request, trial = cases[name]
        for attempt in range(1, args.runs + 1):
            for arm, revision in (("candidate", None), ("baseline", baseline)):
                number += 1
                folder = args.out.resolve() / f"{number:02}"
                folder.mkdir(parents=True)
                repo, names, start = build(folder, trial, args.skill, revision)
                context = trial.context(repo) if hasattr(trial, "context") else ""  # what the message alone would not tell the worker
                (folder / "prompt.md").write_text(prompt_for(repo, names, request, context))
                notes = args.out / ".runs" / f"{number:02}.json"  # out of the worker's sight: it names the case
                notes.parent.mkdir(exist_ok=True)
                notes.write_text(json.dumps(
                    {"skill": args.skill, "case": name, "arm": arm, "attempt": attempt, **start,
                     "installed": names, "source": revision or "working tree at " + git(ROOT, "rev-parse", "HEAD").strip()}, indent=2))
                print(f"{folder / 'prompt.md'}  {name}  {arm}{'' if names else ' (no skill)'}")
    print("\nGive each prompt.md to its own fresh worker, on the same model. Each worker saves its reply as answer.md. "
          f"Then run: trial.py grade --out {args.out}")


def cmd_relay(args):
    """A worker that may start agents asks by writing agents/<name>.json. Some trials script the answer."""
    folder = args.out.resolve() / args.number
    meta = json.loads((args.out / ".runs" / f"{args.number}.json").read_text())
    trial, repo = load(meta["skill"])[meta["case"]][1], folder / "project"
    asked = sorted((repo / "agents").glob("*.json"), key=lambda path: path.stat().st_mtime_ns)
    path = next((path for path in asked if path.stem == args.agent), None)
    if not path:
        sys.exit(f"error: run {args.number} has not asked for an agent named {args.agent}")
    reply = trial.reply(repo, asked.index(path)) if hasattr(trial, "reply") else None
    if reply is None:
        print(f"{path.stem}: start a real agent on {json.loads(path.read_text())['model']} with the prompt in {path}. "
              "Return its final message unedited.")
    else:
        print(f"{path.stem}: start nothing. Return this as its final message:\n\n{reply}\n")


def cmd_grade(args):
    rows, clean = [], True
    for path in sorted(args.out.resolve().glob(".runs/*.json")):
        folder = path.parent.parent / path.stem
        meta, answer = json.loads(path.read_text()), folder / "answer.md"
        if not answer.exists():
            checks = None
        else:
            trial = load(meta["skill"])[meta["case"]][1]
            checks = trial.grade(Result(folder, meta, answer.read_text()))
        failed = [name for name, passed in (checks or {}).items() if not passed]
        clean &= meta["arm"] == "baseline" or (checks is not None and not failed)
        rows.append({**meta, "folder": folder.name, "checks": checks})
        score = "NO REPLY SAVED" if checks is None else f"{len(checks) - len(failed)}/{len(checks)}"
        print(f"{folder.name}  {meta['case']}  {meta['arm']}  {score}{'  failed: ' + ', '.join(failed) if failed else ''}")
    if not rows:
        sys.exit(f"error: no prepared runs in {args.out}")
    (args.out / "results.json").write_text(json.dumps(rows, indent=2))
    return 0 if clean else 1


def cmd_selftest(_):
    """Every grader accepts a good result, and every check rejects the bad result written for it."""
    def result(trial, act):
        with tempfile.TemporaryDirectory() as temp:
            repo, _, start = build(Path(temp), trial)
            return trial.grade(Result(Path(temp), start, act(repo)))

    wrong, total = [], 0
    trials = [(name, trial) for skill in skills_with_trials() for name, (_, trial) in load(skill).items() if trial]
    acts = dict.fromkeys((trial, act) for _, trial in trials for act in (trial.good, *trial.bad.values()))
    with ThreadPoolExecutor() as pool:  # one build for each distinct result
        results = dict(zip(acts, pool.map(lambda pair: result(*pair), acts)))
    for name, trial in trials:
        good = results[trial, trial.good]
        wrong += [f"{name}: {check} rejects the good result" for check, passed in good.items() if not passed]
        wrong += [f"{name}: {check} has no bad result to reject" for check in set(good) - set(trial.bad)]
        for check, act in trial.bad.items():
            total += 1
            if results[trial, act].get(check, True):
                wrong.append(f"{name}: {check} accepts its bad result")
    print("\n".join(wrong) or f"{total} bad results rejected")
    return 1 if wrong else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list").set_defaults(run=cmd_list)
    prepare = commands.add_parser("prepare")
    prepare.add_argument("--out", type=Path, required=True)
    prepare.add_argument("--skill", required=True)
    prepare.add_argument("--case", action="append")
    prepare.add_argument("--baseline", default="origin/main", help="a Git revision, or none for no skill at all")
    prepare.add_argument("--runs", type=int, default=1, help="attempts per case and side")
    prepare.set_defaults(run=cmd_prepare)
    relay = commands.add_parser("relay")
    relay.add_argument("--out", type=Path, required=True)
    relay.add_argument("--run", dest="number", metavar="NN", required=True, help="the run's number, such as 03")
    relay.add_argument("--agent", required=True, help="the name in the worker's START line")
    relay.set_defaults(run=cmd_relay)
    grade = commands.add_parser("grade")
    grade.add_argument("--out", type=Path, required=True)
    grade.set_defaults(run=cmd_grade)
    commands.add_parser("selftest").set_defaults(run=cmd_selftest)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
