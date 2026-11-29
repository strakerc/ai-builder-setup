"""Every ```bash / ```zsh / ```sh block in the guides must survive zsh.

People paste these into an interactive zsh on the Mac, where history
expansion is on: an unquoted or double-quoted `!` followed by text (like
`!foo` or `"hi!there"`) is replaced from history or fails with "event not
found". This is a static check. `zsh -n` doesn't help here, because history
expansion only happens in an interactive shell, so the real test is pasting
the blocks on a Mac.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FENCE = re.compile(r"^```(bash|zsh|sh)\s*\n(.*?)^```", re.S | re.M)


def risky_bangs(line: str) -> list[str]:
    """Return the `!...` fragments zsh would try to expand in this line."""
    out, i, quote = [], 0, None
    while i < len(line):
        ch = line[i]
        if quote == "'":
            if ch == "'":
                quote = None
        elif ch == "\\":
            i += 2
            continue
        elif ch == "'" and quote is None:
            quote = "'"
        elif ch == '"':
            quote = None if quote == '"' else '"'
        elif ch == "#" and quote is None and (i == 0 or line[i - 1].isspace()):
            break  # comment
        elif ch == "!":
            nxt = line[i + 1] if i + 1 < len(line) else ""
            if nxt and not nxt.isspace() and nxt not in "=(":
                out.append(line[i:i + 8])
        i += 1
    return out


def shell_blocks():
    for md in sorted(REPO.rglob("*.md")):
        if ".git" in md.parts:
            continue
        text = md.read_text(encoding="utf-8")
        for m in FENCE.finditer(text):
            start = text[:m.start()].count("\n") + 2
            for n, line in enumerate(m.group(2).splitlines()):
                yield md.relative_to(REPO), start + n, line


class ShellBlockTests(unittest.TestCase):
    def test_checker_itself(self):
        self.assertEqual(risky_bangs("echo 'hi!there'"), [])
        self.assertEqual(risky_bangs("if [ ! -f x ]; then :; fi"), [])
        self.assertEqual(risky_bangs("echo hi  # wow!really"), [])
        self.assertEqual(risky_bangs("echo \\!x"), [])
        self.assertTrue(risky_bangs('echo "hi!there"'))
        self.assertTrue(risky_bangs("git log !HEAD"))

    def test_blocks_have_no_history_expansion(self):
        found = [f"{path}:{n}: {line.strip()}" for path, n, line in shell_blocks() if risky_bangs(line)]
        self.assertEqual(found, [], "zsh would history-expand these lines:\n" + "\n".join(found))

    def test_there_are_blocks_to_check(self):
        self.assertGreater(sum(1 for _ in shell_blocks()), 10)


if __name__ == "__main__":
    unittest.main()
