#!/usr/bin/env python3
"""Print a reviewer brief for one PR from the resolved review profile.

  brief.py <pr> --head <full-sha> [--ticket KEY ...] [--root DIR] [--config PATH]

Hand the output to each reviewer, helper or serial pass, unedited apart from PR-specific notes added after it.
The brief names every guidance file, tracker policy and enabled reference, asks for separate Standards and Spec
passes, and gives the `references` entries `ledger.py record` requires, so briefs cannot drift between rounds.
"""
import argparse
import json
from pathlib import Path

from review_config import SKILL, resolve


def brief(number, head, tickets, root, config=None):
    policy = resolve(root, config)
    root = Path(root).resolve()
    shown = lambda path: (f"bundled/{Path(path).name}" if Path(path).is_relative_to(SKILL)
                          else f"repository/{Path(path).relative_to(root)}")
    files = lambda paths: "\n".join(f"  - `{shown(p)}`" for p in paths) or "  - none configured"
    refs = list(policy["references"]) + [f"ticket:{key}" for key in tickets]
    skeleton = [{"ref": name, "status": "checked | na | open", "note": "what you checked, or why not"} for name in refs]
    sections = [
        f"# Review PR #{number} at `{head}`",
        "Review this exact head. Read every file below before the diff; they are the review policy "
        f"(revision `{policy['revision'][:12]}`).",
        "## Guidance\n" + files(policy["guidance"]),
        "## Ticket policy\n" + files(policy["tracker"]["policy"]),
        "## References\nGive each one a result. A reference that does not apply to this change is `na` with the "
        "reason; one you could not finish is `open`, which keeps the round from closing.\n" + "\n".join(
            f"- **{name}**\n" + files(paths) for name, paths in policy["references"].items())
        + "".join(f"\n- **ticket:{key}**: map every acceptance criterion to evidence at this head." for key in tickets),
        "## Two passes\nRun a Standards pass (the guidance and references) and a Spec pass (the ticket's criteria, "
        "or the PR's stated contract when it has no ticket). Keep their outcomes separate; a pass on one never "
        "masks a failure on the other.",
        "## Report back\nFor each finding: the `reference` it came from (one of the names above), `axis`, "
        "`severity`, `file:line` at this head and the observation. Then this list, filled in:\n\n```json\n"
        + json.dumps(skeleton, indent=2) + "\n```",
    ]
    if policy["disabled"]:
        sections.insert(5, "Disabled by the profile, not checked: " + ", ".join(policy["disabled"]) + ".")
    return "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pr", type=int)
    parser.add_argument("--head", required=True)
    parser.add_argument("--ticket", action="append", default=[])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--config")
    args = parser.parse_args()
    try:
        print(brief(args.pr, args.head, args.ticket, args.root, args.config), end="")
    except (ValueError, OSError) as error:
        parser.exit(2, f"brief.py: review configuration error: {error}\n")
