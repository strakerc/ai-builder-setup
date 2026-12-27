"""Check the release note in a PR description before it merges.

release-please uses the text between two marker lines in a squash-merged PR's
description in place of the commit message. If it can't read that text, it
leaves the change out of the changelog, and out of the release, with no error
on the PR. This finds that while the note can still be fixed.

    python -m tools.release_note        reads the description from PR_BODY
"""

from __future__ import annotations

import os
import re
import sys

BEGIN, END = "BEGIN_COMMIT_OVERRIDE", "END_COMMIT_OVERRIDE"
SENTENCE = re.compile(r"(feat|fix|perf|revert|docs)(\([\w./-]+\))?!?: \S.*")
FOOTER = re.compile(r"(Release-As|BREAKING CHANGE): \S.*")


def problems(body: str) -> list[str]:
    """What release-please would misread. Empty when the note is fine, or there's none."""
    body = body.replace("\r\n", "\n")
    if BEGIN not in body and END not in body:
        return []
    if body.count(BEGIN) != 1 or body.count(END) != 1 or body.index(BEGIN) > body.index(END):
        return [f"{BEGIN} and {END} must each appear once, in that order. Don't name them anywhere else."]
    note = body.split(BEGIN)[1].split(END)[0].strip()
    lines = [line for line in map(str.strip, note.splitlines()) if line]
    if lines and FOOTER.fullmatch(lines[0]):
        return [f"A sentence such as `feat(setup): ...` must come before this line, or it's ignored: {lines[0]!r}"]
    return [f"Each line must be a whole sentence that starts with its type, such as `fix(setup): ...`: {line!r}"
            for line in lines if not (SENTENCE.fullmatch(line) or FOOTER.fullmatch(line))]


def main(out=print) -> int:
    found = problems(os.environ.get("PR_BODY", ""))
    for line in found:
        out(line)
    if not found:
        out("The release note is fine, or there's none and the PR title will be used.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
