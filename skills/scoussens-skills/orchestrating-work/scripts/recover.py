#!/usr/bin/env python3
"""Recovery checkpoint for a lead whose orb or checkout may be lost, with the committed work of one branch.

Usage:
  recover.py save --handle ID [--root DIR] [--branch REF --base REF]
  recover.py check --handle ID [--root DIR] [--store DIR]
  recover.py restore --handle ID [--root DIR] [--store DIR]

persistence.py owns every record this script touches; it is the only writer of run records, and this script
calls it. save checkpoints the lead's records to its store (its lead record, goals, each run's files, including
the pause marker and the report cursor, and the configured decision ledger with its notes) and, with --branch and
--base, bundles the commits of BASE..BRANCH there too. It lists what is not committed under `uncommitted`.

check runs every test restore runs and writes nothing: the checkpoint's digest and completeness, the decisions
settings and the bundle against this checkout. restore puts back missing or damaged records, keeps newer ones,
puts the branch back under its own name or, when that name holds other work, under recovered/<name>-<commit>,
and prints the commands that resume the lead. It never overwrites a valid file, moves a branch or edits an
installed hook; it reports how each harness's hook stands, as harness-discovery saved it.

Prints JSON. A refusal prints one line starting "error:" on stderr and exits 1. Standard library and git only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True
import persistence  # noqa: E402

RUN_PY = SCRIPTS / "run.py"
AMP_HOOK = Path(".amp") / "plugins" / "orchestrate-resume.ts"


def lead_of(root, handle):
    records = Path(root) / ".orchestrate"
    lead, _, fault = persistence.find_lead(records, handle)
    if fault or not lead:
        raise persistence.Refusal(f"recovery fault: {fault or f'{handle} has no lead record under {records}'}; "
                                  "run run.py resume, which says how to restore or start it")
    return records, lead


def save(args):
    root = Path(args.root).resolve()
    if bool(args.branch) != bool(args.base):
        raise persistence.Refusal("--branch and --base go together: the bundle holds the commits of BASE..BRANCH")
    records, lead = lead_of(root, args.handle)
    if not lead.get("store"):
        raise persistence.Refusal(f"lead {lead['id']} has no store, so a checkpoint would not outlive this checkout. "
                                  f"Set {persistence.STORE_ENV} outside the checkout, or run run.py resume with "
                                  "--store <folder>, then save again (references/recovery.md)")
    locator = persistence.checkpoint(records, lead["id"])
    branch = args.branch and persistence.export_branch(records, lead["id"], args.branch, args.base)
    try:
        dirty = persistence.git(root, "status", "--porcelain", "--untracked-files=all").splitlines()
    except persistence.Refusal:
        dirty = []  # not a Git checkout: there is no committed work to tell apart
    carried = {entry["path"] for entry in persistence.verified_checkpoint(locator)[0]["files"]}
    return {"ok": True, "lead": lead["id"], "store": str(persistence.store_dir(lead["store"])),
            "generation": locator["generation"], "branch": branch or None,
            "uncommitted": [line[3:] for line in dirty if line[3:] not in carried
                            and not line[3:].startswith((".orchestrate/", ".amp/"))]}


def check(args):
    store, locator, point, _, branch = persistence.restorable(args.root and Path(args.root).resolve(), args.handle,
                                                              args.store)
    return {"ok": True, "lead": point["lead"], "generation": locator["generation"], "files": len(point["files"]),
            "branch": branch and {key: branch[key] for key in ("branch", "commit", "base")}}


def amp_hook(top):
    """Whether the installed Amp hook names a run.py that exists: a path with a version in it goes stale when the
    skill updates. Reads the hook; never writes it."""
    path = Path(top) / AMP_HOOK
    if not path.is_file():
        return None
    found = re.search(r"const RUN_PY = '([^']+)'", path.read_text(encoding="utf-8"))
    if not found:
        return {"runPy": None, "ok": False}
    target = Path(found.group(1))
    return {"runPy": found.group(1), "ok": (target if target.is_absolute() else Path(top) / target).is_file()}


def restore(args):
    out = persistence.restore(args.root and Path(args.root).resolve(), args.handle, args.store)
    root = Path(out["root"])
    records = root / ".orchestrate"
    store = args.store or os.environ.get(persistence.STORE_ENV)
    cli, q = f"python3 -B {shlex.quote(str(RUN_PY))}", shlex.quote
    lead = persistence.read_record(persistence.lead_path(records, out["lead"]))[0]
    out["next"] = [f"{cli} resume --root {q(str(root))} --handle {q(args.handle)}"
                   + (f" --store {q(str(store))}" if store else "")]
    goals, _ = persistence.goals_of(records, out["lead"])
    runs, _ = persistence.runs_of(records, {goal["id"] for goal in goals})
    for run in runs:
        try:
            recorded = json.loads((run / "state.json").read_text(encoding="utf-8"))["run"]["root"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if recorded and Path(recorded).resolve() != root.resolve():
            out["next"].append(f"{cli} sync {q(str(run))} --writer {q(args.handle)} --root {q(str(root))} "
                               "--seen <token from next>, which moves the run from the lost checkout to this one")
    try:
        top = persistence.git(root, "rev-parse", "--show-toplevel")
    except persistence.Refusal:
        top = None
    if top:
        exclude = Path(top) / persistence.git(top, "rev-parse", "--git-path", "info/exclude")
        if ".orchestrate/" not in (exclude.read_text().split() if exclude.exists() else []):
            exclude.parent.mkdir(parents=True, exist_ok=True)
            with exclude.open("a") as handle:
                handle.write(".orchestrate/\n")
    out["hooks"] = {"coverage": persistence.hook_coverage(root, lead or {}), "amp": top and amp_hook(top)}
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("save", help="checkpoint the lead's records and bundle one branch into its store")
    p.add_argument("--root", default=".", help="the repository that holds .orchestrate/")
    p.add_argument("--handle", required=True, help="the lead's own handle")
    p.add_argument("--branch", help="the local branch to bundle; needs --base")
    p.add_argument("--base", help="the commit the branch starts from, left out of the bundle")
    p.set_defaults(func=save)
    for name, func, text in (("check", check, "test everything restore needs; write nothing"),
                             ("restore", restore, "put the records and the branch back without overwriting")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--root", help="the checkout to restore into; defaults to where the checkpoint was taken")
        p.add_argument("--handle", required=True, help="the lead's own handle")
        p.add_argument("--store", help=f"defaults to {persistence.STORE_ENV}")
        p.set_defaults(func=func)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(args.func(args), indent=2))
        return 0
    except persistence.Refusal as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
