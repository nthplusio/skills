#!/usr/bin/env python3
"""Recovery checkpoint for a lead whose machine or checkout may be lost, with the committed work of one branch.

Usage:
  recover.py binding --handle ID [--root DIR] [--skill DIR --recorder PATH --quality PATH]
  recover.py migrate --handle ID [--root DIR] [--apply --cutover --previous-skill DIR --source DIGEST]
  recover.py rollback --handle ID [--root DIR] [--apply --cutover]
  recover.py rehearse --handle ID [--root DIR]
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
import shlex
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True
import binding  # noqa: E402
import intake  # noqa: E402
import lifecycle  # noqa: E402
import migration  # noqa: E402
import persistence  # noqa: E402
import run  # noqa: E402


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
    with persistence.records_lock(records):
        locator = persistence.checkpoint(records, lead["id"], rotate=args.rotate)
    branch = args.branch and persistence.export_branch(records, lead["id"], args.branch, args.base)
    status = run.git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all") or ""
    dirty = (entry[3:] for entry in status.split("\0") if entry)
    carried = {entry["path"] for entry in persistence.verified_checkpoint(locator)[0]["files"]}
    return {"ok": True, "lead": lead["id"], "store": str(persistence.store_dir(lead["store"])),
            "generation": locator["generation"], "branch": branch or None,
            "uncommitted": [path for path in dirty if path not in carried
                            and not path.startswith((".orchestrate/", ".amp/"))]}


def check(args):
    store, locator, point, _, branch = persistence.restorable(args.root and Path(args.root).resolve(), args.handle,
                                                              args.store)
    return {"ok": True, "lead": point["lead"], "generation": locator["generation"], "files": len(point["files"]),
            "branch": branch and {key: branch[key] for key in ("branch", "commit", "base")}}


def runtime(args):
    root = Path(args.root).resolve()
    records = root / ".orchestrate"
    lead, _, fault = persistence.find_lead(records, args.handle)
    report = binding.inspect(root, lead, skill=args.skill, recorder=args.recorder, quality=args.quality,
                             hook_protocol=args.hook_protocol, hook_skill=args.hook_skill)
    if fault:
        report["mismatches"].append(fault)
    if lead:
        report["hosts"] = lead["hosts"]
        goals, _ = persistence.goals_of(records, lead["id"])
        runs, _ = persistence.runs_of(records, {g["id"] for g in goals})
        report["policies"] = {}
        for ws in runs:
            meta = json.loads((ws / "state.json").read_bytes())["run"]
            observed = binding.policy_revision(meta)
            report["policies"][ws.name] = {"expected": meta.get("policyRevision"), "observed": observed}
            if meta.get("policyRevision") != observed:
                report["mismatches"].append(f"{ws.name}: unbound or incompatible policy revision")
    return {"ok": not (report["mismatches"] or report["hookMismatches"]), **report}


def hooks(args):
    root = Path(args.root).resolve()
    with persistence.records_lock(root / ".orchestrate"):
        records, lead = lead_of(root, args.handle)
        persistence.require_consistent_history(records)
        persistence.require_binding(records, lead)
        persistence.check_members(records, lead)
        if persistence.pending(records):
            raise persistence.Refusal("finish the ordinary journal with resume before recording hooks")
        path = persistence.lead_path(records, lead["id"])
        host = lead["hosts"].setdefault(args.host, {})
        for key, status in (("entry", args.entry), ("turnEnd", args.turn_end)):
            if status == "disabled" and not (args.reason or "").strip():
                raise persistence.Refusal("give --reason for disabling a hook")
            host[key] = {"status": status, **({"reason": args.reason} if status == "disabled" else {})}
        host.update(hook=args.entry, at=persistence.now())
        lead["revision"] += 1
        persistence.commit(records, "hooks", [(path, persistence.file_sha(path), persistence.encode(lead))])
        persistence.checkpoint(records, lead["id"])
        return {"ok": True, "host": args.host, **host}


def restore(args):
    out = persistence.restore(args.root and Path(args.root).resolve(), args.handle, args.store)
    root = Path(out["root"])
    records = root / ".orchestrate"
    store = args.store or os.environ.get(persistence.STORE_ENV)
    cli, q = binding.invocation()["run"], shlex.quote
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
    coverage, gap = persistence.hook_coverage(root, lead or {})
    out["hooks"] = {"coverage": coverage, "amp": top and binding.installed_amp(top)}
    if gap:
        out["hooks"]["facts"] = gap
    return out


@intake.invocation()
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func in (("binding", runtime), ("hooks", hooks), ("migrate", migration.transition), ("rollback", migration.transition)):
        p = sub.add_parser(name)
        p.add_argument("--root", default=".")
        p.add_argument("--handle", required=True)
        p.set_defaults(func=func)
        if name == "binding":
            p.add_argument("--skill")
            p.add_argument("--recorder")
            p.add_argument("--quality")
            p.add_argument("--hook-protocol", type=int)
            p.add_argument("--hook-skill")
        elif name == "hooks":
            p.add_argument("--host", required=True)
            for stage in ("--entry", "--turn-end"):
                p.add_argument(stage, choices=("installed", "exercised", "disabled", "unavailable"), required=True)
            p.add_argument("--reason")
        else:
            p.add_argument("--apply", action="store_true", help="without this flag the preview writes nothing")
            p.add_argument("--cutover", action="store_true", help="confirm old writers and hooks stopped and isolated")
            p.add_argument("--source", help="the reviewed preview's generation digest")
            p.add_argument("--previous-skill", help="separate installation retained for rollback")
    p = sub.add_parser("rehearse", help="copy a migrated generation into a private root and store for a trial reservation")
    p.add_argument("--root", default=".")
    p.add_argument("--handle", required=True)
    p.set_defaults(func=migration.rehearse)
    p = sub.add_parser("save", help="checkpoint the lead's records and bundle one branch into its store")
    p.add_argument("--rotate", action="store_true", help="verify a separate generation even without changed records")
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
    except (persistence.Refusal, lifecycle.LifecycleError, run.Refusal, OSError, ValueError, KeyError, TypeError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
