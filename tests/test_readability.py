"""Keeps the READMEs easy to read: a short summary first, no walls of text, and
things named in words rather than bare ticket numbers."""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SUMMARY_WORDS, PARAGRAPH_WORDS = 80, 210
CODE = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b|(?<![\w/&])#\d+\b")
NOT_TICKETS = {"SHA-1", "SHA-256", "UTF-8", "UTF-16"}


def blocks(text):
    """Paragraphs and list items, without code blocks, comments and tables."""
    text = re.sub(r"^[ \t]*```.*?^[ \t]*```[ \t]*$", "\n", text, flags=re.S | re.M)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"^[ \t]*\|.*$", "", text, flags=re.M)
    text = re.sub(r"^(?=[ \t]*(?:[-*]|\d+\.)[ \t])", "\n", text, flags=re.M)
    return [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]


def problems(text):
    found, parts = [], blocks(text)
    if not parts or not parts[0].startswith("# "):
        return ["doesn't start with a title"]
    if len(parts) < 2 or parts[1].startswith(("#", "- ", "* ", "1. ")):
        found.append("no summary paragraph right after the title")
    elif len(parts[1].split()) > SUMMARY_WORDS:
        found.append(f"the summary is {len(parts[1].split())} words; the most is {SUMMARY_WORDS}")
    for b in parts[1:]:
        if len(b.split()) > PARAGRAPH_WORDS:
            found.append(f"a paragraph of {len(b.split())} words (the most is {PARAGRAPH_WORDS}): {b[:60]!r}")
        prose = re.sub(r"`[^`]*`|\[[^\]]*\]\([^)]*\)", "", b)      # code and links explain themselves
        for code in CODE.findall(prose):
            if code not in NOT_TICKETS:
                found.append(f"{code} on its own; say what it is, or link it")
    return found


class ReadabilityTests(unittest.TestCase):
    def test_every_readme(self):
        readmes = [REPO / "README.md", *sorted(REPO.glob("*/README.md")), *sorted(REPO.glob("*/*/README.md"))]
        self.assertGreaterEqual(len(readmes), 3)
        for path in readmes:
            with self.subTest(str(path.relative_to(REPO))):
                self.assertEqual(problems(path.read_text(encoding="utf-8")), [])

    def test_catches_each_problem(self):
        for text, ok in (("# T\n\nShort.\n", True), ("# T\n\n## Next\n", False), ("Intro\n", False),
                         ("# T\n\n" + "w " * 81, False), ("# T\n\nShort.\n\n" + "w " * 211, False),
                         ("# T\n\nShort.\n\nSee ABC-123.\n", False), ("# T\n\nShort.\n\nSee #12.\n", False),
                         ("# T\n\nSee `ABC-123` and [the fix (#12)](https://x).\n", True),
                         ("# T\n\nShort.\n\n```\n" + "w " * 300 + "\n```\n", True)):
            with self.subTest(text[:30]):
                self.assertEqual(problems(text) == [], ok)


if __name__ == "__main__":
    unittest.main()
