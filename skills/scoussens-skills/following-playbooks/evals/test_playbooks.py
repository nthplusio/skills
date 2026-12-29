"""Every playbook file is listed, has the agreed shape and has an eval case.

Run with python3 -B -m unittest discover -s <this directory>.
"""

import json
from pathlib import Path
import re
import unittest

SKILL = Path(__file__).resolve().parent.parent
MAX_WORDS = 450  # stated in references/maintaining.md
SECTIONS = ["Steps", "Done when", "Report"]


def problems(skill):
    found = []
    files = {path.stem: path.read_text() for path in (skill / "playbooks").glob("*.md")}
    rows = re.findall(r"^\| \[([^\]]+)\]\(playbooks/([^)]+)\.md\) \|", (skill / "SKILL.md").read_text(), re.M)
    cases = [case["name"] for case in json.loads((skill / "evals" / "evals.json").read_text())["evals"]]
    listed = [target for _, target in rows]
    found += [f"{name}: add one row to the table in SKILL.md" for name in files if listed.count(name) != 1]
    found += [f"{target}: the table in SKILL.md lists it, but playbooks/{target}.md is missing"
              for target in listed if target not in files]
    found += [f"{target}: its row is labeled {label}; use the file name" for label, target in rows if label != target]
    for name, text in files.items():
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name):
            found.append(f"{name}: name the file in lower-case words joined by hyphens")
        if not re.match(r"# \S.*\n\nUse when ", text):
            found.append(f"{name}: open with a title, then a line starting `Use when`")
        sections = re.findall(r"^## (.+)$", text, re.M)
        if [s for s in sections if s != "Traps"] != SECTIONS:
            found.append(f"{name}: use the sections {', '.join(SECTIONS)} in that order, with only Traps added")
        if not re.search(r"^## Steps\n\n1\. \*\*", text, re.M):
            found.append(f"{name}: number the steps and start each with a bold action")
        if len(text.split()) > MAX_WORDS:
            found.append(f"{name}: {len(text.split())} words is over {MAX_WORDS}; replace a rule instead of adding one")
        if not any(case.startswith(name + "-") for case in cases):
            found.append(f"{name}: add a case named {name}-<situation> to evals/evals.json")
    return found


class Playbooks(unittest.TestCase):
    def test_every_playbook_is_listed_shaped_and_has_a_case(self):
        self.assertTrue(list((SKILL / "playbooks").glob("*.md")))
        self.assertEqual(problems(SKILL), [])


if __name__ == "__main__":
    unittest.main()
