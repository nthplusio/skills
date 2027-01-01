#!/usr/bin/env python3
"""Check an ontology audit record against the commit it cites. Python 3.9+, standard library only.

Usage: python3 findings.py check RECORD.json --root REPOSITORY

Reads the repository through Git and writes nothing. On success it prints the
findings in rank order and exits 0. Otherwise it names each problem and exits 1.
"""

import argparse
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys

AREAS_FILE = Path(__file__).resolve().parent.parent / "references" / "areas.md"
STATUSES = ("finding", "clear", "not-applicable", "unknown")
VERDICTS = ("no-change", "fix", "graph-trial")
VALUE = ("high", "medium")  # low-value candidates belong in the report's list of things left alone
EFFORT = ("small", "medium", "large")
TWO_SIDED = ("identity", "vocabulary")  # the finding is a disagreement, so it needs both sides
MAX_FINDINGS = 5
MIN_QUOTE = 8  # shorter quotes match almost any line


def area_ids():
    return re.findall(r"^## `([a-z-]+)`", AREAS_FILE.read_text(encoding="utf-8"), re.M)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def git(root, *args):
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def check_citation(root, commit, item, cache):
    path, line, quote = item.get("file"), item.get("line"), item.get("quote")
    if not text(path) or not isinstance(line, int) or isinstance(line, bool) or line < 1 or not text(quote):
        return "needs `file`, `line` (1 or more) and `quote`"
    if "\n" in quote.strip():
        return f"{path}:{line}: quote one line, not several"
    if path != posixpath.normpath(path):  # Git reads both spellings, so one place could count twice
        return f"{path}: write the path as `{posixpath.normpath(path)}`, from the repository root"
    if path not in cache:
        cache[path] = git(root, "show", f"{commit}:{path}")
    if cache[path] is None:
        return f"{path} is not in the commit"
    lines = cache[path].split("\n")
    if line > len(lines):
        return f"{path} has {len(lines)} lines, not {line}"
    wanted, actual = " ".join(quote.split()), " ".join(lines[line - 1].split())
    if len(wanted) < MIN_QUOTE and wanted != actual:
        return f"{path}:{line}: quote at least {MIN_QUOTE} characters, or the whole line"
    if wanted not in actual:
        near = [n for n, body in enumerate(lines, 1) if wanted in " ".join(body.split())]
        hint = f"; that text is on line {near[0]}" if near else "; that text is nowhere in the file"
        return f"{path}:{line} does not contain the quote{hint}"
    return None


def names(finding):
    """Every area a finding covers."""
    also = finding.get("also", [])
    return [finding.get("area"), *(also if isinstance(also, list) else [])]


def check_finding(finding, known, root, commit, cache):
    problems = [f"`{key}` must be a sentence" for key in ("claim", "harm", "checked", "first_step") if not text(finding.get(key))]
    if not isinstance(finding.get("also", []), list):
        problems.append("`also` must be a list of area ids")
    problems += [f"unknown area {name!r}; use one of {', '.join(known)}" for name in names(finding) if name not in known]
    if finding.get("value") not in VALUE:
        problems.append(f"`value` must be one of {', '.join(VALUE)}")
    if finding.get("effort") not in EFFORT:
        problems.append(f"`effort` must be one of {', '.join(EFFORT)}")
    evidence = finding.get("evidence")
    if not isinstance(evidence, list) or not all(isinstance(item, dict) for item in evidence):
        return problems + ["`evidence` must be a list of objects"]
    places = set()
    for item in evidence:
        if "searched" in item:
            if not text(item["searched"]) or not text(item.get("result")):
                problems.append("a search needs `searched` and `result`")
            continue
        fault = check_citation(root, commit, item, cache)
        if fault:
            problems.append(fault)
        else:
            places.add((item["file"], item["line"]))
    need = 2 if any(name in TWO_SIDED for name in names(finding)) else 1
    if len(places) < need:
        problems.append(f"needs {need} valid file and line citation(s), has {len(places)}")
    return problems


def check_graph(graph, findings):
    if not isinstance(graph, dict) or not isinstance(graph.get("recommended"), bool):
        return ["graph: `recommended` must be true or false"]
    if not graph["recommended"]:
        return [] if text(graph.get("reason")) else ["graph: say in `reason` why the codebase does not need one"]
    problems = [f"graph: `{key}` must be a sentence" for key in ("question", "asked_in", "joins", "owner") if not text(graph.get(key))]
    relations, sources = graph.get("relations"), graph.get("sources")
    if relations != "unknown" and not (isinstance(relations, list) and len(relations) >= 3 and all(map(text, relations))):
        problems.append('graph: `relations` must list three or more, or be "unknown"')
    if not (isinstance(sources, list) and len(set(map(str, sources))) >= 3 and all(map(text, sources))):
        problems.append("graph: `sources` must list three or more systems")
    problems += [f"graph: fix identity finding {f.get('id')} before recommending a graph" for f in findings if "identity" in names(f)]
    return problems


def ranked(findings):
    """Best value for effort first, and never before a finding it depends on. Returns (order, ids stuck in a cycle)."""
    left = sorted(findings, key=lambda f: (VALUE.index(f["value"]), EFFORT.index(f["effort"]), f["id"]))
    order = []
    while left:
        done = {f["id"] for f in order}
        ready = next((f for f in left if set(f.get("after", [])) <= done), None)
        if ready is None:
            return order, [f["id"] for f in left]
        order.append(ready)
        left.remove(ready)
    return order, []


def check(record, root):
    """Returns (problems, ranked findings)."""
    if not isinstance(record, dict):
        return ["the record must be a JSON object"], []
    problems, known = [], area_ids()
    if record.get("schema_version") != 1:
        problems.append("`schema_version` must be 1")
    if not text(record.get("question")):
        problems.append("`question` must say what the owner wants to be able to answer")
    commit = record.get("commit")
    if not text(commit) or not re.fullmatch(r"[0-9a-f]{40,64}", commit) or git(root, "cat-file", "-e", f"{commit}^{{commit}}") is None:
        return problems + ["`commit` must be the full hash of a commit in this repository"], []

    areas, findings = record.get("areas"), record.get("findings")
    for name, items in (("areas", areas), ("findings", findings)):
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            return problems + [f"`{name}` must be a list of objects"], []

    if not all(text(area.get("id")) for area in areas):
        return problems + ["every area needs an `id`"], []
    ids = [f.get("id") for f in findings]
    if not all(map(text, ids)) or len(set(ids)) != len(ids):
        return problems + ["every finding needs its own `id`"], []
    if len(findings) > MAX_FINDINGS:
        problems.append(f"{len(findings)} findings; keep the best {MAX_FINDINGS} and list the rest as left alone")
    cache = {}
    for f in findings:
        problems += [f"{f['id']}: {p}" for p in check_finding(f, known, root, commit, cache)]
        after = f.get("after", [])
        if not isinstance(after, list) or not all(a in ids and a != f["id"] for a in after):
            problems.append(f"{f['id']}: `after` must list the ids of other findings")

    listed = [a.get("id") for a in areas]
    problems += [f"area {name}: listed {listed.count(name)} times; list it once" for name in known if listed.count(name) != 1]
    problems += [f"area {name!r} is not in references/areas.md" for name in listed if name not in known]
    used = {name for f in findings for name in names(f) if isinstance(name, str)}
    for area in areas:
        name, status = area.get("id"), area.get("status")
        if status not in STATUSES:
            problems.append(f"area {name}: `status` must be one of {', '.join(STATUSES)}")
        elif (status == "finding") != (name in used):
            problems.append(f"area {name}: status is {status}, but {'a' if name in used else 'no'} finding names it")
        if not text(area.get("basis")):
            problems.append(f"area {name}: `basis` must say what you read")

    problems += check_graph(record.get("graph"), findings)
    verdict, graph = record.get("verdict"), record.get("graph")
    wants_graph = isinstance(graph, dict) and graph.get("recommended") is True
    if verdict not in VERDICTS:
        problems.append(f"`verdict` must be one of {', '.join(VERDICTS)}")
    elif (verdict == "graph-trial") != wants_graph:
        problems.append("the verdict and `graph.recommended` disagree")
    elif (verdict == "no-change") != (not findings and not wants_graph):
        problems.append(f"verdict is {verdict}, but the record holds {len(findings)} finding(s)")
    if problems:
        return problems, []
    order, stuck = ranked(findings)
    return ([f"`after` runs in a circle through {', '.join(stuck)}"], []) if stuck else ([], order)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check"])
    parser.add_argument("record", type=Path)
    parser.add_argument("--root", type=Path, required=True, help="the audited repository")
    args = parser.parse_args()
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"error: cannot read the record: {error}", file=sys.stderr)
        return 1
    problems, order = check(record, args.root)
    if problems:
        print("\n".join(f"- {p}" for p in problems), file=sys.stderr)
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        return 1
    print(f"verdict: {record['verdict']}")
    for place, f in enumerate(order, 1):
        wait = f" (after {', '.join(f['after'])})" if f.get("after") else ""
        print(f"{place}. {f['id']} {f['area']}, value {f['value']}, effort {f['effort']}{wait}: {f['first_step']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
