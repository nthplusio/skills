#!/usr/bin/env python3
"""use_check.py -- who wrote a change, and whether the record of someone using it holds.

    python3 use_check.py writer <head> --base <ref> [--pr-body <file>]   # models the commits name
    python3 use_check.py check <assessments.json>                        # what each ready PR's record still owes

Run both from the target repository. Neither needs the forge. `writer` reads whole commit messages: a trailer sits
in the body, which `git log --oneline` and `%s` leave out. Technique 14 of references/verification-playbook.md says
who does the check; `use_check` in references/report.md is the record. `ledger.py record` refuses a `ready`
assessment whose record has gaps, and the approval and landing helpers hold.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

BY = ("separate-agent", "reviewer")
WROTE = re.compile(r"^\W*(?:(?:co-authored|co-developed|generated|written|created|assisted)-by\s*:"
                   r"|(?:generated|written|created|co-authored) (?:with|by)\b:?)\s*(.+)$", re.I)
FAMILY = re.compile(r"\b(?:claude|gpt|codex|gemini|grok|glm|kimi|qwen|deepseek|llama|mistral|minimax|nemotron)\b.*\d"
                    r"|\bclaude (?:opus|sonnet|haiku|fable|mythos)\b", re.I)


def attributions(text):
    """(models, other) named by the lines of a commit message or PR body that say who wrote it."""
    models, other = [], []
    for line in text.splitlines():
        found = WROTE.match(line)
        if found:
            name = re.sub(r"\s*[<(\[].*$", "", found[1].lstrip("[")).strip()
            (models if FAMILY.search(name) else other).append(name if FAMILY.search(name) else line.strip())
        elif re.match(r"[\w-]*(?:thread|session)[\w-]*\s*:", line, re.I):
            other.append(line.strip())
    return models, other


def writer(head, base, body="", root="."):
    """What the commits in base..head and the PR body say about who wrote the change; None when Git cannot read them."""
    log = subprocess.run(["git", "-C", str(root), "log", "--format=%an%x00%B%x01", f"{base}..{head}", "--"],
                         capture_output=True, text=True)
    if log.returncode:
        return None
    models, other = attributions(body)
    commits = [entry.strip("\n").partition("\0") for entry in log.stdout.split("\x01") if entry.strip()]
    for author, _, message in commits:
        named, rest = attributions(message)
        models += ([author] if FAMILY.search(author) else []) + named
        other += rest
    return {"commits": len(commits), "models": list(dict.fromkeys(models)), "other": list(dict.fromkeys(other))}


def slug(model):
    return re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")


def names(model, text):
    """Whether text names this exact model: `anthropic/claude-opus-5-5` names Claude Opus 5.5, not Claude Opus 5."""
    wanted = slug(model.rpartition("/")[2].partition("@")[0])
    return bool(wanted and re.search(rf"(?:^|-){re.escape(wanted)}(?![a-z0-9]|-\d)", slug(text)))


def gaps(assessment, root="."):
    """What the record that someone used this change still owes, one message each."""
    if any(d.get("id") == "use-check" and d.get("waiver") for d in assessment["decisions"]):
        return []
    record = assessment.get("use_check")
    if not isinstance(record, dict):
        return ["no use_check: have a separate agent use the change and record it (technique 14 of "
                "verification-playbook.md)"]
    if "skipped" in record:
        return [] if isinstance(record["skipped"], str) and record["skipped"].strip() else [
            "use_check.skipped must say why nobody can use this change"]
    said = lambda key: isinstance(record.get(key), str) and record[key].strip()
    missing = [key for key in ("writer", "checker", "by", "head") if not said(key)]
    if missing:
        return [f"use_check needs {', '.join(missing)}"]
    owed = []
    if record["by"] not in BY:
        owed.append(f"use_check.by is {' or '.join(BY)}")
    elif record["by"] == "reviewer" and not said("reason"):
        owed.append("use_check.reason must say why no separate agent could be started")
    if record["head"] != assessment["head"] and not assessment.get("carried"):
        owed.append(f"use_check was made at {record['head'][:9]}, not the reviewed head {assessment['head'][:9]}; "
                    "check again at this head")
    tried = record.get("tried")
    if not isinstance(tried, list) or not tried or not all(isinstance(t, str) and t.strip() for t in tried):
        owed.append("use_check.tried lists each thing tried and what happened")
    found = writer(assessment["head"], assessment["base"], root=root)
    unnamed = [model for model in (found or {}).get("models", []) if not names(model, record["writer"])]
    if unnamed:
        owed.append(f"use_check.writer says {record['writer']!r}, but the commits name {', '.join(unnamed)}")
    wrote = ", ".join([record["writer"], *unnamed])
    if record["by"] == "separate-agent" and names(record["checker"], wrote) and not said("reason"):
        owed.append(f"{record['checker']} also wrote this change; use_check.reason must say why no other model did "
                    "the check")
    return owed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    look = commands.add_parser("writer")
    look.add_argument("head")
    look.add_argument("--base", required=True)
    look.add_argument("--pr-body", type=Path)
    commands.add_parser("check").add_argument("assessments", type=Path)
    args = parser.parse_args()
    if args.command == "writer":
        found = writer(args.head, args.base, args.pr_body.read_text() if args.pr_body else "")
        if found is None:
            sys.exit(f"Git cannot read {args.base}..{args.head} here; fetch both and run this in the target repository")
        print(json.dumps(found, indent=2))
        if not found["models"]:
            print("No commit names a model. Read the lines under `other` and any session they link, then record the "
                  "writer as a person or as unknown.", file=sys.stderr)
        return 0
    owed = 0
    for item in json.loads(args.assessments.read_text())["assessments"]:
        ready = any(d["kind"] == "ready" for d in item["decisions"])
        for gap in gaps(item) if ready else []:
            owed += 1
            print(f"#{item['number']}: {gap}")
    print("every ready PR's use_check holds" if not owed else f"{owed} gap(s); none of these PRs is ready yet")
    return 1 if owed else 0


if __name__ == "__main__":
    sys.exit(main())
