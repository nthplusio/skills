#!/usr/bin/env python3
"""Check a UI standards audit ledger. The format is in references/ledger.md.

  ui_audit.py check   LEDGER   exit 1 and list every gap: missing captures, mocked data
                               without a reason, rules not measured on every page,
                               unsupported proposals, majorities reopening an owner's ruling
  ui_audit.py matrix  LEDGER   print one JSON line per capture still missing
  ui_audit.py summary LEDGER   print the counts a report may quote
"""
import argparse
import json
import sys
from pathlib import Path

STATUSES = {"pass", "breach", "n/a"}
METHODS = {"lint", "code", "rendered"}
ENFORCE = {"component", "lint", "review"}


def load(path):
    path = Path(path)
    return json.loads(path.read_text()), path.resolve().parent


def rendered_pages(ledger):
    return [p for p in ledger.get("pages", []) if not p.get("excluded")]


def missing(ledger):
    """Every page × state × role × theme × viewport that has no capture."""
    gaps = []
    for page in rendered_pages(ledger):
        have = {(c.get("state"), c.get("role"), c.get("theme"), c.get("viewport")) for c in page.get("captures", [])}
        for state in page.get("states") or ["default"]:
            for role in page.get("roles") or ["anonymous"]:
                for theme in ledger.get("themes", []):
                    for viewport in ledger.get("viewports", []):
                        if (state, role, theme, viewport) not in have:
                            gaps.append({"page": page["id"], "route": page.get("route"), "state": state,
                                         "role": role, "theme": theme, "viewport": viewport})
    return gaps


def check(ledger, base):
    errors = []
    for key in ("commit", "document"):
        if not ledger.get(key):
            errors.append(f"ledger: `{key}` is missing; every citation refers to it")
    if not ledger.get("themes") or not ledger.get("viewports"):
        errors.append("ledger: `themes` and `viewports` must each list at least one entry; read them from the settings")
    pages = ledger.get("pages", [])
    if not pages:
        errors.append("ledger: no pages; inventory every route from the routes file, including public pages")
    ids = [p.get("id") for p in pages]
    if len(ids) != len(set(ids)):
        errors.append("pages: page ids must be unique")
    for page in pages:
        pid = page.get("id")
        excluded = page.get("excluded")
        if excluded is not None and not (isinstance(excluded, str) and excluded.strip()):
            errors.append(f"page {pid}: `excluded` must be a sentence saying why it cannot be rendered")
        for c in page.get("captures", []):
            name = f"page {pid} capture {c.get('state')}/{c.get('role')}/{c.get('theme')}/{c.get('viewport')}"
            data = c.get("data")
            if data not in ("real", "mocked"):
                errors.append(f"{name}: `data` must be real or mocked")
            elif data == "mocked" and not page.get("mock_reason"):
                errors.append(f"{name}: mocked data needs `mock_reason` on the page; render it against the real stack or say why it cannot be")
            file = c.get("file")
            if not file or not (base / file).is_file():
                errors.append(f"{name}: capture file {file!r} does not exist")
    for gap in missing(ledger):
        errors.append("missing capture: {page} {state}/{role}/{theme}/{viewport}".format(**gap))

    for rule in ledger.get("rules", []):
        rid = rule.get("id")
        if rule.get("source") not in ("written", "proposed"):
            errors.append(f"rule {rid}: `source` must be written or proposed")
        if not rule.get("text") or not rule.get("where"):
            errors.append(f"rule {rid}: needs the rule's `text` and the `where` it is written")
        methods = str(rule.get("method", "")).split("+")
        if not rule.get("method") or set(methods) - METHODS:
            errors.append(f"rule {rid}: `method` must be lint, code or rendered, or two joined with +")
        if not rule.get("measure"):
            errors.append(f"rule {rid}: `measure` must say exactly what was measured on each page")
        results = rule.get("results", {})
        unmeasured = [pid for pid in ids if pid not in results]
        if unmeasured:
            errors.append(f"rule {rid}: no result for {len(unmeasured)} page(s): {', '.join(map(str, unmeasured))}")
        for pid, result in results.items():
            if pid not in ids:
                errors.append(f"rule {rid}: result for unknown page {pid}")
            status = result.get("status")
            if status not in STATUSES:
                errors.append(f"rule {rid} on {pid}: `status` must be pass, breach or n/a")
            elif status != "pass" and not result.get("evidence"):
                errors.append(f"rule {rid} on {pid}: {status} needs `evidence`")

    rulings = {}
    for ruling in ledger.get("rulings", []):
        rid = ruling.get("id")
        if not ruling.get("quote") or not ruling.get("source"):
            errors.append(f"ruling {rid}: needs the owner's exact `quote` and the `source` it came from")
        rulings[rid] = ruling

    for prop in ledger.get("proposals", []):
        pid = prop.get("id")
        if not prop.get("wording"):
            errors.append(f"proposal {pid}: needs `wording` in the document's own voice")
        follow, broken = prop.get("follow", []), prop.get("break", [])
        ruled = prop.get("ruling")
        if ruled is not None:
            # The owner already decided this pattern. The count sizes the fix; it does not reopen the ruling.
            if ruled not in rulings:
                errors.append(f"proposal {pid}: ruling {ruled!r} is not in `rulings`")
            if prop.get("decision") and not prop.get("premise_changed"):
                errors.append(f"proposal {pid}: follows ruling {ruled}; a decision on it needs `premise_changed`, "
                              "saying what the count shows the ruling assumed wrongly, or drop the decision")
        elif (len(follow) <= len(broken) or len(follow) < 3) and not prop.get("decision"):
            errors.append(f"proposal {pid}: {len(follow)} follow and {len(broken)} break is not a clear majority; "
                          "add the owner's `decision` or drop it")
        enforce = prop.get("enforce") or {}
        if enforce.get("kind") not in ENFORCE or not enforce.get("detail"):
            errors.append(f"proposal {pid}: `enforce` needs a kind (component, lint or review) and the detail of how")
    return errors


def summary(ledger):
    pages = ledger.get("pages", [])
    captures = [c for p in pages for c in p.get("captures", [])]
    out = {
        "commit": ledger.get("commit"),
        "pages": len(pages),
        "excluded": {p["id"]: p["excluded"] for p in pages if p.get("excluded")},
        "mocked_pages": {p["id"]: p["mock_reason"] for p in pages if any(c.get("data") == "mocked" for c in p.get("captures", []))},
        "captures": len(captures),
        "themes": ledger.get("themes"),
        "viewports": ledger.get("viewports"),
        "missing_captures": len(missing(ledger)),
        "rules": [],
        "proposals": [],
        "bugs": len(ledger.get("bugs", [])),
    }
    for rule in ledger.get("rules", []):
        results = rule.get("results", {}).values()
        out["rules"].append({"id": rule.get("id"), "method": rule.get("method"),
                             **{s: sum(r.get("status") == s for r in results) for s in sorted(STATUSES)}})
    for prop in ledger.get("proposals", []):
        out["proposals"].append({"id": prop.get("id"), "follow": len(prop.get("follow", [])),
                                 "break": len(prop.get("break", [])), "enforce": (prop.get("enforce") or {}).get("kind"),
                                 "decision": bool(prop.get("decision")), "ruling": prop.get("ruling")})
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "matrix", "summary"])
    parser.add_argument("ledger")
    args = parser.parse_args(argv)
    try:
        ledger, base = load(args.ledger)
    except (OSError, json.JSONDecodeError) as error:
        parser.exit(2, f"Cannot read the ledger: {error}\n")
    if args.command == "check":
        errors = check(ledger, base)
        for error in errors:
            print(error)
        if errors:
            print(f"✗ {len(errors)} gap(s); fix the ledger or the audit and run check again", file=sys.stderr)
            return 1
        print("✓ ledger complete")
    elif args.command == "matrix":
        for gap in missing(ledger):
            print(json.dumps(gap))
    else:
        print(json.dumps(summary(ledger), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
