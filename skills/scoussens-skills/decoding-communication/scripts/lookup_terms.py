#!/usr/bin/env python3
"""Print the glossary entries that occur in a text.

Usage: lookup_terms.py <glossary.json> <text-file>     ("-" reads the text from stdin)

Matching ignores case, spacing, hyphens, and a plural "s". An entry's "match" phrases
replace its term and aliases when present. Symbols are ignored, so "C++" matches a bare "C", and
vowel signs are ignored in scripts such as Devanagari.
"""
import json
import re
import sys
import unicodedata


def plain(text):
    return unicodedata.normalize("NFC", text).lower().replace("’", "'")


def pattern(phrase):
    words = re.findall(r"(?:[^\W_]|')+", plain(phrase))
    if not words:
        return re.compile(r"(?!)")  # an empty phrase, or one with no letters, matches nothing
    return re.compile(r"(?<![^\W_])" + r"[\W_]*".join(map(re.escape, words)) + r"(?:'?s)?(?![^\W_])")


def lookup(glossary, text):
    text = plain(text)
    return [e for e in glossary
            if any(pattern(p).search(text) for p in e.get("match") or [e["term"], *(e.get("aliases") or [])])]


def render(e):
    line = f"- {e['term']} [{e['status']}]: {e.get('meaning') or 'nobody has said what it means.'}"
    return line + (f" Clash: {e['clash']}" if e.get("clash") else "")


def main(argv):
    if len(argv) != 3 or argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    text = sys.stdin.read() if argv[2] == "-" else open(argv[2], encoding="utf-8").read()
    hits = lookup(json.load(open(argv[1], encoding="utf-8")), text)
    print("\n".join(map(render, hits)) or "No glossary terms occur in this text.")


if __name__ == "__main__":
    main(sys.argv)
