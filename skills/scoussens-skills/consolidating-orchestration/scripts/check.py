"""Check an orchestration result against its committed scope, ledger and ADRs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

import decisions as decision_ledger


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sections(text):
    parts = re.split(r'^## (.+?) *$', text, flags=re.M)
    result = {}
    for heading, body in zip(parts[1::2], parts[2::2]):
        require(heading not in result, f'duplicate ## {heading}')
        result[heading] = body.strip()
    return result


def decisions(doc, ledger_link):
    body = doc.get('Decisions', '')
    if body == '- None recorded.':
        return {}
    rows = {}
    for line in body.splitlines():
        if not line.strip() or line == ledger_link:
            continue
        match = re.fullmatch(r'- (D[1-9][0-9]*): (.+)', line)
        require(match, 'expected - D1: ... under ## Decisions')
        ident, detail = match.groups()
        require(ident not in rows, f'duplicate decision {ident}')
        rows[ident] = detail
    require(rows, 'include ## Decisions with rows or - None recorded.')
    return rows


def check_adr(plan, directory, link):
    match = re.fullmatch(r'\.\./((?:adr|decisions)/[^/()\s]+\.md)', link)
    require(match, f'use a direct relative Markdown link into docs/adr or docs/decisions: {link}')
    adr = (plan.parent.parent / match[1]).absolute()
    require(adr.resolve() == adr and adr.is_relative_to(directory),
            f'use a relative Markdown link into {directory} without symlinks: {link}')
    require(adr.is_file() and not adr.stat().st_mode & 0o100, f'{link}: use a regular non-executable file')
    diff = subprocess.run(['git', '--literal-pathspecs', 'diff', '--quiet', '--no-renames', '--diff-filter=a',
                           'HEAD', '--', adr], capture_output=True)
    require(diff.returncode == 0, f'{link}: link an existing ADR unchanged or add a new one')
    text = adr.read_bytes().decode().replace('\r\n', '\n')
    doc = sections(text)
    statuses = re.findall(r'^Status: *(.*)$', text, re.M)
    if 'Status' in doc:
        statuses.append(doc['Status'])
    require(statuses == ['Accepted'], f'{link}: expected Accepted status')
    for heading in ('Context', 'Consequences'):
        require(doc.get(heading), f'{link}: fill in ## {heading}')
    require(doc.get('Decision') or doc.get('Choice'), f'{link}: fill in ## Decision or ## Choice')


def check(plan, directory):
    require(plan.parent == Path('docs/plans') and plan.suffix == '.md' and plan.resolve() == plan.absolute(),
            'run from repository root with docs/plans/<slug>.md')
    require(plan.is_file() and not plan.stat().st_mode & 0o100, 'use a regular non-executable result file')
    require(directory.is_relative_to(Path.cwd()), 'ADR directory must be inside the repository')
    base = subprocess.run(['git', 'show', f'HEAD:{plan}'], capture_output=True, encoding='utf-8')
    require(base.returncode == 0, f'cannot read committed plan HEAD:{plan}')
    marker = f'<!-- orchestration-result: {plan.stem} -->'
    legacy = f'<!-- orchestration-outcome: {plan.stem} -->'
    first, _, body = base.stdout.partition('\n')
    active = f'<!-- orchestration-plan: {plan.stem} {sha256(body.encode()).hexdigest()} -->'
    committed = base.stdout.splitlines()
    require(first == active or marker in committed or legacy in committed, 'wrong committed plan marker or checksum')
    ledger_path = decision_ledger.workspace_path(Path.cwd()).relative_to(Path.cwd())
    ledger_link = f'[Decision ledger](../../{ledger_path.as_posix()})'
    original = decisions(sections(base.stdout), ledger_link)
    text = plan.read_bytes().decode().replace('\r\n', '\n')
    markers = [line for line in text.splitlines() if '<!-- orchestration-' in line]
    require(markers in ([marker], [legacy]), f'replace the active marker with {marker} on its own line')
    # A plan consolidated before the rename keeps its old marker and ## Outcome until it is next consolidated.
    summary_heading = 'Result' if markers == [marker] else 'Outcome'
    doc = sections(text)
    for heading in (summary_heading, 'Criteria and evidence', 'Delivery', 'Follow-ups'):
        require(doc.get(heading), f'fill in ## {heading}')
    rows = decisions(doc, ledger_link)
    require(rows.keys() == original.keys(),
            f'decisions differ from HEAD: missing {sorted(original.keys() - rows.keys())}, '
            f'unrelated {sorted(rows.keys() - original.keys())}')
    if not rows:
        return

    ledger = json.loads(ledger_path.read_text(encoding='utf-8'))
    require(isinstance(ledger, dict) and isinstance(ledger.get('entries'), list), 'expected ledger entries')
    for ident, detail in rows.items():
        matches = [e for e in ledger['entries'] if isinstance(e, dict) and e.get('id') == ident]
        require(len(matches) == 1, f'{ident}: missing or duplicate ledger entry')
        entry = matches[0]
        status = entry.get('status')
        require(status in decision_ledger.STATUSES and detail.startswith(f'{status} '),
                f'{ident}: check ledger status ({status})')
        require(status != 'open' or doc[summary_heading].startswith('Cancelled:'), f'{ident}: still open')
        disposition, sep, summary = detail[len(status) + 1:].partition(' · ')
        require(sep and summary.strip() and '](' not in summary, f'{ident}: expected · summary without links')
        if disposition == 'local':
            continue
        link = re.fullmatch(r'ADR \[([^\]]+)\]\(([^()\s]+)\)', disposition)
        require(link, f'{ident}: use local or ADR with a relative link')
        ruling = entry.get('ruling')
        words = ruling.get('text') if isinstance(ruling, dict) else None
        force = decision_ledger.in_force(entry)
        answered = force == 'ruling' and isinstance(words, str) and words.strip()
        require(answered or (force == 'choice' and decision_ledger.delivered(entry)),
                f'{ident}: not eligible for an ADR; it needs a current ruling, or a standing choice whose card was delivered')
        check_adr(plan, directory, link[2])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', type=Path, help='docs/plans/<slug>.md, from the repository root')
    parser.add_argument('--adr-dir', type=Path, default=Path('docs/adr'), help='repository ADR directory')
    args = parser.parse_args()
    try:
        check(args.plan, args.adr_dir.resolve())
    except (OSError, ValueError, RuntimeError, decision_ledger.Refusal) as error:
        parser.error(str(error))
    print(f'{args.plan}: result checks passed')
