#!/usr/bin/env python3
"""Print a reviewer brief for one PR from the resolved review profile.

  brief.py <pr> --head <full-sha> [--ticket KEY ...] [--root DIR] [--config PATH] [--again "<why>"]

Hand the output to each reviewer, helper or serial pass, unedited apart from PR-specific notes added after it.
The brief names every guidance file, tracker policy and enabled reference, asks for separate Standards and Spec
passes, and gives the `references` entries `ledger.py record` requires, so briefs cannot drift between rounds.

It refuses (exit 3) when the ledger already holds an assessment of this head under the same policy revision
with a result for every reference, because reviewing it again repeats work: carry that assessment with reapprove.py --carry instead. Pass
--again with the reason (new discussion, a requirement change) when a fresh review is really needed.
"""
import argparse
import json
from pathlib import Path

from review_config import SKILL, resolve
from review_requests import collect, reconcile
from risk_proof import configured


def can_reuse(repo, number, head):
    import ledger
    markers = [m for m in ledger.handled_requests(repo) if m["number"] == number and m["head"] == head]
    state = reconcile(collect(repo, number), markers, ledger.me())
    return state["coverage"] == "complete" and not state["unhandled"]


def prior(number, head, revision, history, refs):
    """The latest saved assessment of this exact head under this policy revision that gives a result for every
    reference in `refs`, or None. One without those results, such as one saved before references were recorded,
    cannot close the round, so this head still needs a review."""
    same = [a for a in history if a["number"] == number and a["head"] == head
            and a["evidence_inputs"].get("policy") == revision
            and set(refs) <= {r.get("ref") for r in a.get("references") or []}]
    return same[-1] if same else None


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
        "`severity`, `file:line` at this head and the observation. When one person owes the answer, such as the "
        "author who owes screenshots or a test run, give their forge login as `owner_login`; the report lists it "
        "under waiting on someone else, not as a question for the round's user. When one decision gates more than "
        "one PR, give the same `subject` on each, written `<kind>:<id>` such as `adr:183` or `linear:IL-4073`. "
        "Then this list, filled in:\n\n```json\n"
        + json.dumps(skeleton, indent=2) + "\n```",
    ]
    obligations = configured(policy)
    sections.insert(5, "## Proof\nFor each applicable reference, collect the required evidence at the exact head "
                    "and base. Record additional kinds required by prose in `required_proof`. Report gaps, not "
                    "a pass based on command exit alone. See `references/risk-proof.md`."
                    + "".join(f"\n- {name}: {', '.join(sorted(kinds))}" for name, kinds in obligations.items()))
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
    parser.add_argument("--again", help="why this head needs another review despite a saved assessment")
    args = parser.parse_args()
    try:
        policy = resolve(args.root, args.config)
        revision = policy["revision"]
        refs = list(policy["references"]) + [f"ticket:{key}" for key in args.ticket]
        text = brief(args.pr, args.head, args.ticket, args.root, args.config)
    except (ValueError, OSError) as error:
        parser.exit(2, f"brief.py: review configuration error: {error}\n")
    if not args.again:
        import ledger
        repo = ledger.repo_slug()
        saved = prior(args.pr, args.head, revision, ledger.assessment_history(repo), refs) if repo else None
        if saved and can_reuse(repo, args.pr, args.head):
            parser.exit(3, f"brief.py: #{args.pr} was assessed at {args.head[:9]} under this policy on "
                           f'{saved["assessed_at"]} (round {saved.get("round")}), with a result for every '
                           f'reference; carry it with reapprove.py {args.pr} --carry, or pass --again "<why>" '
                           "to review it again\n")
    print(text, end="")
    if args.again:
        print(f"\nReviewing this head again because: {args.again}")
