"""Every skill's front matter must read the same in a strict YAML parser."""

import json
import re
import unittest

from tools.install_rules import SKILLS_DIR

FIELD = re.compile(r"^([A-Za-z][\w-]*): (.+)$")


def problems(text):
    """What's wrong with a SKILL.md's front matter, as a list of messages."""
    m = re.match(r"---\n(.*?)\n---\n", text.replace("\r\n", "\n"), re.S)
    if not m:
        return ["no front matter between --- lines"]
    fields, bad = {}, []
    for line in m[1].split("\n"):
        f = FIELD.match(line)
        if not f:
            bad.append(f"not a one-line `key: value`: {line!r}")
            continue
        fields[f[1]] = f[2]
    for key in ("name", "description"):
        if key not in fields:
            bad.append(f"no {key}")
    value = fields.get("description", '""')
    try:
        # A double-quoted YAML value with only \" and \\ escapes is also a JSON string.
        if not isinstance(json.loads(value), str):
            raise ValueError
    except ValueError:
        bad.append('description isn\'t in double quotes, with any " or \\ inside escaped')
    return bad


class SkillFrontMatterTests(unittest.TestCase):
    def test_every_skill(self):
        files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path.parent.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(problems(text), [])
                self.assertIn(f"\nname: {path.parent.name}\n", text)

    def test_catches_unquoted_and_unescaped(self):
        for value, ok in (('"Use when: a #1 fix"', True), ('"say \\"hi\\""', True), ("Use when: now", False),
                          ("Fix issue #1", False), ('"say "hi""', False)):
            with self.subTest(value):
                self.assertEqual(problems(f"---\nname: x\ndescription: {value}\n---\n") == [], ok)


if __name__ == "__main__":
    unittest.main()
