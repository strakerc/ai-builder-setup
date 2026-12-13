"""Write shared/rules.md into the agents' global instruction files.

The rules go between two marker lines, so everything else in the file is left
alone and running it again only replaces what's between the markers:

    <!-- machine-setup:rules:start -->
    ...rules...
    <!-- machine-setup:rules:end -->

Targets: ~/.claude/CLAUDE.md (Claude Code) and ~/.codex/AGENTS.md (Codex).
A missing file is created. An existing file is backed up next to itself
before any change, and keeps its line endings (CRLF or LF).

Before writing, it shows the change to each file and asks y/n. --yes skips
the question (for when the person has already seen the --dry-run output and
said yes); --dry-run shows the change and writes nothing.

Run through the runner:  python machine_setup.py rules [--dry-run] [--yes]
"""

from __future__ import annotations

import difflib
import shutil
import time
from pathlib import Path

START = "<!-- machine-setup:rules:start -->"
END = "<!-- machine-setup:rules:end -->"

REPO = Path(__file__).resolve().parent.parent
RULES_FILE = REPO / "shared" / "rules.md"


def default_targets(home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    return [home / ".claude" / "CLAUDE.md", home / ".codex" / "AGENTS.md"]


def detect_newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def build_block(rules: str, newline: str) -> str:
    body = rules.replace("\r\n", "\n").strip("\n")
    block = "\n".join([START, body, END])
    return block.replace("\n", newline)


def merge(existing: str | None, rules: str) -> str:
    """Return the new file text. existing=None means the file doesn't exist."""
    if existing is None:
        return build_block(rules, "\n") + "\n"
    nl = detect_newline(existing)
    block = build_block(rules, nl)
    start = existing.find(START)
    end = existing.find(END, start + 1) if start != -1 else -1
    if start != -1 and end != -1:
        return existing[:start] + block + existing[end + len(END):]
    if start != -1 or end != -1:
        raise ValueError("found only one of the machine-setup rules markers; fix the file by hand")
    if existing == "":
        return block + nl
    sep = "" if existing.endswith(nl * 2) else (nl if existing.endswith(nl) else nl * 2)
    return existing + sep + block + nl


def read_text(path: Path) -> str | None:
    if not path.exists():
        return None
    # newline="" keeps \r\n as-is so the file's line endings survive.
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = path.with_name(f"{path.name}.bak-{stamp}")
    n = 1
    while dest.exists():
        dest = path.with_name(f"{path.name}.bak-{stamp}-{n}")
        n += 1
    shutil.copy2(path, dest)
    return dest


def show_diff(path: Path, old: str | None, new: str, out=print) -> None:
    out(f"Would update {path}:" if old is not None else f"Would create {path}:")
    diff = difflib.unified_diff(
        (old or "").replace("\r\n", "\n").splitlines(),
        new.replace("\r\n", "\n").splitlines(),
        fromfile=str(path) if old is not None else "/dev/null",
        tofile=str(path), lineterm="")
    for line in diff:
        out("  " + line)


def ask_yes_no(question: str, inp=input, out=print) -> bool:
    while True:
        try:
            answer = inp(f"{question} [y/n] ").strip().lower()
        except EOFError:
            out("")
            return False
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        out("  Please answer y or n.")


def all_current(targets: list[Path] | None = None, rules: str | None = None) -> bool:
    """True when every target already holds exactly these rules."""
    targets = targets or default_targets()
    if rules is None:
        rules = RULES_FILE.read_text(encoding="utf-8")
    for path in targets:
        old = read_text(path)
        if old is None or merge(old, rules) != old:
            return False
    return True


def install(targets: list[Path] | None = None, rules: str | None = None,
            dry_run: bool = False, yes: bool = False, inp=input, out=print) -> list[Path]:
    """Install the rules. Returns the paths that changed (or would change).

    Shows each change first. Writes a file only after a y (or with yes=True);
    a dry run writes nothing.
    """
    targets = targets or default_targets()
    if rules is None:
        rules = RULES_FILE.read_text(encoding="utf-8")
    changed = []
    for path in targets:
        old = read_text(path)
        new = merge(old, rules)
        if old == new:
            out(f"[ok] {path}: rules already up to date.")
            continue
        show_diff(path, old, new, out)
        if dry_run:
            changed.append(path)
            continue
        if not yes and not ask_yes_no(f"Write these rules to {path}?", inp, out):
            out(f"  Left {path} as it was.")
            continue
        changed.append(path)
        if old is not None:
            out(f"Backed up {path} to {backup(path)}")
        write_text(path, new)
        out(f"Wrote rules to {path}")
    if dry_run:
        out("Dry run: nothing was written.")
    return changed
