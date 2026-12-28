"""The glossary lookup finds the terms that occur in a text, and only those."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "lookup_terms.py"
GLOSSARY = [
    {"term": "Paper boat", "status": "documented", "meaning": "a trial release"},
    {"term": "freeze", "aliases": ["froze"], "status": "draft", "meaning": "save a copy", "clash": "Listeners hear stop."},
    {"term": "shelf", "match": ["on the shelf"], "status": "confirmed", "meaning": "waiting for release"},
    {"term": "Ana's list", "aliases": None, "status": "draft", "meaning": "open bugs"},
    {"term": "café", "status": "draft", "meaning": "the test site"},
    {"term": "gizmo", "status": "unknown"},
    {"term": "🚀", "aliases": [""], "status": "draft", "meaning": "shipped"},
]


class Lookup(unittest.TestCase):
    def look(self, text, from_file=False):
        with tempfile.TemporaryDirectory() as tmp:
            glossary, source = Path(tmp) / "glossary.json", Path(tmp) / "text.txt"
            glossary.write_text(json.dumps(GLOSSARY), encoding="utf-8")
            source.write_text(text, encoding="utf-8")
            command = [sys.executable, "-B", str(SCRIPT), str(glossary), str(source) if from_file else "-"]
            return subprocess.run(command, input="" if from_file else text, capture_output=True, encoding="utf-8", check=True,
                                  env={**os.environ, "PYTHONIOENCODING": "cp1252"}).stdout

    def terms(self, text, **how):
        return [line[2:line.index(" [")] for line in self.look(text, **how).splitlines() if line.startswith("- ")]

    def test_spelling_variants_match(self):
        for text in ("Paper-boat it", "PAPER BOATS", "paperboat", "a paper  boat's end"):
            self.assertEqual(self.terms(text), ["Paper boat"], text)

    def test_every_term_in_the_text_is_listed(self):
        self.assertEqual(self.terms("They froze the paper boat."), ["Paper boat", "freeze"])

    def test_parts_of_other_words_do_not_match(self):
        self.assertEqual(self.terms("Antifreeze, newspaper boat, the caf is shut, freezer, éfreeze, freezeé."), [])

    def test_match_phrases_replace_a_common_word(self):
        self.assertEqual(self.terms("Buy a shelf"), [])
        self.assertEqual(self.terms("It is on the shelf"), ["shelf"])

    def test_accents_and_curly_apostrophes_match(self):
        for text, term in (("Ana’s list", "Ana's list"), ("the caf\u00e9", "café"), ("the cafe\u0301", "café")):
            self.assertEqual(self.terms(text), [term], text)

    def test_output_carries_status_and_clash(self):
        self.assertEqual(self.look("Freeze it."), "- freeze [draft]: save a copy Clash: Listeners hear stop.\n")

    def test_a_term_nobody_has_explained_is_still_listed(self):
        self.assertIn("- gizmo [unknown]: nobody has said", self.look("The gizmo?"))

    def test_text_can_come_from_a_file(self):
        self.assertEqual(self.terms("Freeze it.", from_file=True), ["freeze"])

    def test_no_match_is_said_plainly(self):
        self.assertEqual(self.look("Nothing here."), "No glossary terms occur in this text.\n")


if __name__ == "__main__":
    unittest.main()
