#!/usr/bin/env python3
"""Change a PR's branch at the moderate or major work level, bound to the head you reviewed.

    branch_write.py update-branch <n> --repo OWNER/REPO --head <full-sha> --authority <a.json> [--write]
    branch_write.py push-fix <n> --repo OWNER/REPO --head <full-sha> --authority <a.json> [--remote origin] [--write]

update-branch merges the base into the PR branch through GitHub, which refuses
when the head is no longer <head>. push-fix pushes the commits on the local
HEAD, which must descend from <head>, with a lease on <head>, never a force.
The moderate level caps a fix at MINOR_LINES changed lines; larger work is
major-level work for a worker. Either write makes a new head: review it again
before any approval, and a push by you means you pushed last.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import ledger
from ledger import assessments, check_authority, record_write
from risk_proof import require_identity
from review_write import api

MINOR_LINES = 50


def git(*args):
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode:
        if args[0] == "push" and re.search(r"^!\t[^\t]+\t\[(?:remote )?rejected\]", result.stdout, re.M):
            raise Rejected("git push failed: rejected")
        raise RuntimeError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


class Rejected(RuntimeError):
    pass


def changed_lines(head, local):
    total = 0
    for line in git("diff", "--numstat", f"{head}..{local}").splitlines():
        added, deleted, _ = line.split("\t", 2)
        total += int(added) + int(deleted) if added != "-" else MINOR_LINES + 1
    return total


def check_renames(repo, number, head, base, local="HEAD"):
    fields = iter(git("diff", "--name-status", "-z", "-M", head, local).split("\0"))
    for status in fields:
        if not status:
            break
        old = next(fields)
        new = next(fields) if status.startswith("R") else ""
        if status != "D" and not new:
            continue
        if not re.search(r"(?i)(?:migrat|changelog|\.sql$)", old):
            continue
        item = assessments(repo).get(number, {})
        if not new or item.get("head") != head or not base or item.get("base") != base:
            raise ValueError("preserve migration identity or verify the rename against applied history and checksums")
        require_identity(item, old, new)


def effect(args, *options):
    def run(command, *flags):
        process = subprocess.run([sys.executable, "-B", args.run_py, command, args.workspace, *flags],
                                 capture_output=True, text=True)
        if process.returncode:
            raise RuntimeError(f"HELD: run.py {command} refused; inspect the run before proceeding")
        return json.loads(process.stdout)

    result = run("effect", "--writer", args.writer, "--seen", run("next")["token"], *options)
    if not result["ok"]:
        raise RuntimeError("HELD: effect not recorded")
    return result


def destination(args):
    url = git("remote", "get-url", "--push", "--all", args.remote)
    # The last two parts of the address name the repository; owner/repo-backup is another one.
    named = "/".join(re.split(r"[/:]", re.sub(r"(?:\.git)?/*$", "", url))[-2:])
    if "\n" in url or named.lower() != args.repo.lower():
        raise ValueError(f"remote {args.remote} does not point at {args.repo}")
    return url


def save(path, op):
    # Keep the previous receipt intact if interrupted while replacing it.
    temp = path.with_suffix(".tmp")
    with temp.open("w") as stream:
        json.dump(op, stream)
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def confirmed(args, head, op, evidence=None):
    if not any((w["number"], w["action"], w["head"]) == (args.number, args.action, head)
               for w in ledger.writes(args.repo)):
        if op.get("effect"):
            effect(args, "--settle", op["effect"], "--outcome", "done", "--evidence", evidence)
        record_write(args.repo, args.number, args.action, head)


def reconcile(args, path, op):
    branch = op["branch"]
    intended = op["commit"]
    if op.get("accepted"):
        confirmed(args, args.head, op)
    observed = remote = None
    try:
        head = api(args.pull)["head"]
        if head["ref"] != branch or (head.get("repo") or {}).get("full_name") != args.repo:
            raise RuntimeError("branch identity changed")
        observed = head["sha"]
    except (RuntimeError, OSError, KeyError, TypeError, ValueError, subprocess.TimeoutExpired):
        print("PR head unavailable or branch identity changed")
    try:
        url = destination(args)
        if intended and hashlib.sha256(url.encode()).hexdigest() != op["destination"]:
            raise RuntimeError("push destination changed")
        ref = f"refs/heads/{branch}"
        sha, name = git("ls-remote", "--refs", "--", url, ref).split()
        if name == ref and re.fullmatch(r"[0-9a-f]{40}", sha):
            remote = sha
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired):
        print("Git branch unavailable or destination changed")
    evidence = f"{args.remote}/{branch}: Git {remote}, PR #{args.number} {observed}"
    print(evidence)
    if op.get("rejected"):
        if op.get("effect"):
            effect(args, "--settle", op["effect"], "--outcome", "failed", "--evidence", "Rejected; " + evidence)
        path.unlink()
        if remote not in (None, args.head) or observed not in (None, args.head):
            print("HELD: branch race; write rejected. Review the competing commit.")
        else:
            print("HELD: rejected; review current state before a new attempt.")
        return 1
    elif intended and remote == intended:
        confirmed(args, intended, op, evidence)
        if observed == intended:
            path.unlink()
            print("You pushed last: review the new head, and name another approver where the base requires one.")
            return 0
        if observed in (None, args.head):
            print("HELD: push confirmed by Git; waiting for the PR API. Resume without pushing again.")
            return 1
    elif not intended and remote and remote == observed and remote != args.head and op["base"]:
        # An interrupted PUT has no known result SHA. A moved head alone is not a receipt.
        try:
            commit = api(f"repos/{args.repo}/commits/{remote}")
            parents = [p["sha"] for p in commit["parents"]] if commit["sha"] == remote else None
        except (RuntimeError, OSError, KeyError, TypeError, ValueError, subprocess.TimeoutExpired):
            print("HELD: unknown update outcome; resume when commit parents are available.")
            return 1
        if parents == [args.head, op["base"]]:
            confirmed(args, args.head, op)
            path.unlink()
            print("Base merge confirmed; review the new head.")
            return 0
    if not intended and remote != observed and (remote in (None, args.head) or observed in (None, args.head)):
        print("HELD: unknown update outcome; wait for Git and the PR API to agree, then resume.")
    elif any(value not in (None, args.head, intended) for value in (remote, observed)):
        print("HELD: branch race; inspect the competing commit before further writes.")
    elif op.get("accepted"):
        print("HELD: update request accepted; waiting for the merge commit. Resume without another PUT.")
    else:
        print("HELD: unknown branch outcome; resume to inspect again, never retry the write.")
    return 1


def execute(args, path):
    authority = json.loads(args.authority.read_text())
    check_authority(authority, args.repo, args.number, args.action)
    if path.exists():
        op = json.loads(path.read_text())
        if not (args.resume or args.write) or (op["action"], op["head"], op["remote"], op["workspace"]) != (
                args.action, args.head, args.remote, args.workspace):
            raise ValueError(f"HELD: reconcile {path.name} with the original arguments and --resume")
        return reconcile(args, path, op)
    if args.resume:
        raise ValueError("No pending branch operation; no write attempted.")
    local = None
    if args.action == "push-fix":
        local = git("rev-parse", "HEAD")
        if local == args.head or subprocess.run(["git", "merge-base", "--is-ancestor", args.head, local]).returncode:
            raise ValueError("local HEAD must add commits on top of the reviewed head")
        size = changed_lines(args.head, local)
        if authority["level"] == "moderate" and size > MINOR_LINES:
            raise ValueError(f"{size} changed lines is more than a minor fix ({MINOR_LINES}); "
                             "hand it to a worker at the major level")
        url = destination(args)
    pr = api(args.pull)
    if pr["head"]["sha"] != args.head or pr["state"] != "open":
        raise RuntimeError("HELD: head changed or PR closed; review current state again")
    base = pr.get("base", {}).get("sha")
    if local:
        if (pr["head"].get("repo") or {}).get("full_name") != args.repo:
            raise RuntimeError("HELD: the branch lives in a fork; ask the author to apply the fix")
        check_renames(args.repo, args.number, args.head, base, local)
    if not args.write:
        print(f"HELD: {args.action} #{args.number} at {args.head}; no write authorized")
        return 0
    check_authority(json.loads(args.authority.read_text()), args.repo, args.number, args.action, args.head)
    branch = pr["head"]["ref"]
    op = dict(action=args.action, head=args.head, branch=branch, base=base, commit=local,
              remote=args.remote, workspace=args.workspace)
    if local:
        op["destination"] = hashlib.sha256(url.encode()).hexdigest()
    if args.workspace:
        target = f"{args.remote}/{branch}"
        result = effect(args, "--intend", "push", "--target", target, "--commit", local)
        operation = result["operation"]
        if operation.get("commit") != local or operation["target"] != target:
            raise ValueError("HELD: reconcile the existing push effect first")
        op["effect"] = operation["id"]
        if result["duplicate"]:
            save(path, op)
            return reconcile(args, path, op)
        if effect(args, "--check", op["effect"])["authorized"] is not True:
            raise ValueError("HELD: push effect not authorized")
    save(path, op)
    from round_snapshot import before_effect
    before_effect(args.repo)
    check_authority(json.loads(args.authority.read_text()), args.repo, args.number, args.action, args.head)
    try:
        if local:
            ref = f"refs/heads/{branch}"
            git("push", "--porcelain", f"--force-with-lease={ref}:{args.head}", "--", url, f"{local}:{ref}")
        else:
            api(f"{args.pull}/update-branch", "PUT", {"expected_head_sha": args.head})
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(f"{('git push' if local else 'update-branch')} failed; inspecting remote state.")
        if isinstance(error, Rejected) or (not local and re.search(r"\(HTTP (?:400|401|403|404|409|422)\)", str(error))):
            op["rejected"] = True
            save(path, op)
    else:
        if not local:
            op["accepted"] = True
            save(path, op)
            confirmed(args, args.head, op)
            print(f"Requested a base merge into #{args.number}. GitHub builds the new head shortly; review it again.")
            return 0
    return reconcile(args, path, op)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["update-branch", "push-fix"])
    parser.add_argument("number", type=int)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--authority", type=Path, required=True)
    parser.add_argument("--remote", default="origin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--resume", action="store_true", help="inspect the pending operation without pushing or sending a PUT")
    parser.add_argument("--run-py", help="orchestration owner's run.py for push-fix")
    parser.add_argument("--workspace")
    parser.add_argument("--writer")
    args = parser.parse_args()
    orchestration = (args.run_py, args.workspace, args.writer)
    if any(orchestration) and (not all(orchestration) or args.action != "push-fix"):
        parser.error("use --run-py, --workspace and --writer together for an orchestrated push-fix")
    if args.workspace:
        args.workspace = str(Path(args.workspace).resolve())
    if not re.fullmatch(r"[0-9a-f]{40}", args.head):
        parser.error("--head must be the full SHA you reviewed")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo) or args.number <= 0:
        parser.error("use OWNER/REPO and a positive PR number")
    args.pull = f"repos/{args.repo}/pulls/{args.number}"
    try:
        path = Path(ledger.state_dir(args.repo)) / f"pending-branch-{args.number}.json"
        if not (args.write or args.resume):
            return execute(args, path)
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return execute(args, path)
    except (RuntimeError, ValueError, OSError, KeyError, TypeError) as error:
        print(str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
