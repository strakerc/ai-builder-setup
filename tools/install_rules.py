"""Write shared/rules.md into the agents' global instruction files.

The rules go between two marker lines, so everything else in the file is left
alone and running it again only replaces what's between the markers:

    <!-- machine-setup:rules:start -->
    <!-- machine-setup:rules:version v1.4.0 sha256:<hash of the rules> -->
    ...rules...
    <!-- machine-setup:rules:end -->

The version line says which release the rules came from and holds a hash of
them, so the file itself says what it has, whatever state.json says. It's a
line of its own so the start marker stays the same as before: a clone from
before the version line still finds the block and replaces it, rather than
adding a second one.
- newer rules (from a newer clone) are left alone;
- rules edited by hand since they were written: the step says so, shows the
  difference and asks;
- other rules from an older version, or with no version line, are offered
  the new rules; the same rules from an older release count as current,
  since most releases don't change them.
Markers count only at the start of a line, so a marker quoted in the middle
of a line (in backticks, say) is never taken for the block.

Targets: ~/.claude/CLAUDE.md (Claude Code) and ~/.codex/AGENTS.md (Codex), or
the folders CLAUDE_CONFIG_DIR and CODEX_HOME name (see agent_folders).
A missing file is created. An existing file is backed up next to itself
before any change, and keeps its line endings (CRLF or LF).

The skills in shared/skills/ go with the rules: each SKILL.md is copied to
~/.claude/skills/<name>/SKILL.md (Claude Code) and
~/.agents/skills/<name>/SKILL.md (Codex). The rules point at them, so they
are installed and updated together, with the same show-and-ask step. Only
SKILL.md is copied, and a skill removed from the repo isn't uninstalled.

Before writing, it shows the change to each file and asks y/n. --dry-run shows
the change, writes nothing, and ends with the command that writes exactly that
change: --yes, which skips the question, with --plan and the change's id (see
plan_id). With no id, or when anything it covers has changed since, --yes
writes nothing.

Run through the runner:  python machine_setup.py rules [--dry-run] [--yes --plan ID]
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from tools import agent_folders, file_writes

START = "<!-- machine-setup:rules:start -->"
END = "<!-- machine-setup:rules:end -->"
VERSION_PREFIX = "<!-- machine-setup:rules:version"
START_RE = re.compile(r"^<!-- machine-setup:rules:start -->[ \t]*\r?$", re.M)
END_RE = re.compile(r"^<!-- machine-setup:rules:end -->[ \t]*\r?$", re.M)
VERSION_RE = re.compile(r"<!-- machine-setup:rules:version v(\d+)\.(\d+)\.(\d+) sha256:([0-9a-f]{64}) -->[ \t]*\r?\n?")

REPO = Path(__file__).resolve().parent.parent
RULES_FILE = REPO / "shared" / "rules.md"
SKILLS_DIR = REPO / "shared" / "skills"


def default_targets(home: Path | None = None) -> list[Path]:
    return [agent_folders.claude_dir(home) / "CLAUDE.md", agent_folders.codex_dir(home) / "AGENTS.md"]


def detect_newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def checkout_version(repo: Path = REPO) -> tuple[int, int, int] | None:
    try:
        m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (repo / "version.txt").read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):
        return None
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def body_of(rules: str) -> str:
    return rules.replace("\r\n", "\n").strip("\n")


def body_hash(rules: str) -> str:
    return hashlib.sha256(body_of(rules).encode("utf-8")).hexdigest()


def version_line(rules: str, version: tuple[int, int, int] | None) -> str:
    v = "v{}.{}.{}".format(*(version or (0, 0, 0)))
    return f"{VERSION_PREFIX} {v} sha256:{body_hash(rules)} -->"


def build_block(rules: str, newline: str, version: tuple[int, int, int] | None = None) -> str:
    block = "\n".join([START, version_line(rules, version), body_of(rules), END])
    return block.replace("\n", newline)


@dataclass
class Block:
    start: int                               # where the start marker begins
    end: int                                 # just after the end marker
    version: tuple[int, int, int] | None     # None: no version line (written before there was one)
    hash: str | None                         # the hash the version line holds
    body: str                                # the rules between the markers, LF line endings

    def edited(self) -> bool:
        return self.hash is not None and hashlib.sha256(self.body.encode("utf-8")).hexdigest() != self.hash


def find_block(existing: str) -> Block | None:
    """The rules block in a file, or None. Raises ValueError when the markers
    don't pair up: one without the other, or more than one block."""
    starts, ends = list(START_RE.finditer(existing)), list(END_RE.finditer(existing))
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or ends[0].start() < starts[0].end():
        raise ValueError("the machine-setup rules markers don't pair up (one is missing, or there's more "
                         "than one block); fix the file by hand")
    inner_start, inner_end = starts[0].end(), ends[0].start()
    inner = existing[inner_start:inner_end].lstrip("\r\n")
    m = VERSION_RE.match(inner)
    version = (int(m[1]), int(m[2]), int(m[3])) if m else None
    body = (inner[m.end():] if m else inner).replace("\r\n", "\n").strip("\n")
    return Block(starts[0].start(), ends[0].start() + len(END), version, m[4] if m else None, body)


def block_state(existing: str | None, rules: str, version: tuple[int, int, int] | None) -> str:
    """missing, current, unversioned (the same rules, no version line yet),
    older, edited (by hand since it was written) or newer."""
    block = find_block(existing) if existing is not None else None
    if block is None:
        return "missing"
    if block.version is not None and version is not None and block.version > version:
        return "newer"   # checked first, so an older clone never replaces newer rules
    if block.edited() and (block.version == version or version is None):
        return "edited"
    if block.body == body_of(rules) and not block.edited():
        # Same rules from an earlier release count as current: most releases don't
        # touch the rules, and rewriting only the version line would ask a yes for nothing.
        return "current" if block.version is not None else "unversioned"
    return "older"   # edited at an older release counts here too: the new rules still apply


def merge(existing: str | None, rules: str, version: tuple[int, int, int] | None = None) -> str:
    """Return the new file text. existing=None means the file doesn't exist."""
    if existing is None:
        return build_block(rules, "\n", version) + "\n"
    nl = detect_newline(existing)
    block = build_block(rules, nl, version)
    found = find_block(existing)
    if found is not None:
        return existing[:found.start] + block + existing[found.end:]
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


def write_text(path: Path, text: str) -> bool:
    """Write the file. False, with nothing written, when Windows had it locked
    and someone else changed it before the lock cleared."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return file_writes.write_text(path, text)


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


def all_current(targets: list[Path] | None = None, rules: str | None = None,
                version: tuple[int, int, int] | None = None) -> bool:
    """True when every target holds these rules, or newer ones."""
    targets = targets or default_targets()
    if rules is None:
        rules = RULES_FILE.read_text(encoding="utf-8")
    version = version or checkout_version()
    return all(block_state(read_text(p), rules, version) in ("current", "newer") for p in targets)


def install(targets: list[Path] | None = None, rules: str | None = None,
            dry_run: bool = False, yes: bool = False, inp=input, out=print,
            version: tuple[int, int, int] | None = None) -> list[Path]:
    """Install the rules. Returns the paths that changed (or would change).

    Shows each change first. Writes a file only after a y (or with yes=True);
    a dry run writes nothing.
    """
    targets = targets or default_targets()
    if rules is None:
        rules = RULES_FILE.read_text(encoding="utf-8")
    version = version or checkout_version()
    changed = []
    for path in targets:
        old = read_text(path)
        state = block_state(old, rules, version)
        if state == "current":
            out(f"[ok] {path}: rules already up to date.")
            continue
        if state == "newer":
            have = find_block(old).version
            out(f"[ok] {path} has newer rules (v{'.'.join(map(str, have))}) than this checkout; left as is.")
            continue
        new = merge(old, rules, version)
        if state == "unversioned":
            out(f"{path}: the rules are current; this adds the line that records their version.")
        elif state != "missing" and find_block(old).edited():
            out(f"{path}: the rules block was edited by hand since it was written. Writing would")
            out("replace those edits with this checkout's rules:")
        show_diff(path, old, new, out)
        if dry_run:
            changed.append(path)
            continue
        if not yes and not ask_yes_no(f"Write these rules to {path}?", inp, out):
            out(f"  Left {path} as it was.")
            continue
        if read_text(path) != old:
            out(f"  {path} changed while you were deciding; left it as it is. Run this again.")
            continue
        if old is not None:
            out(f"Backed up {path} to {backup(path)}")
        if not write_text(path, new):
            out(f"  {path} changed while it was being written; left it as it is. Run this again.")
            continue
        changed.append(path)
        out(f"Wrote rules to {path}")
    if dry_run:
        out("Dry run: no rules file was written.")
    return changed


# ---------------------------------------------------------------- skills

def skill_targets(home: Path | None = None, skills_dir: Path = SKILLS_DIR) -> list[tuple[Path, Path]]:
    """(source SKILL.md, installed SKILL.md) for each skill and each agent.
    Codex reads ~/.agents/skills wherever CODEX_HOME points."""
    roots = [agent_folders.claude_dir(home) / "skills", (home or Path.home()) / ".agents" / "skills"]
    sources = sorted(skills_dir.glob("*/SKILL.md")) if skills_dir.is_dir() else []
    return [(src, root / src.parent.name / "SKILL.md") for root in roots for src in sources]


def skill_text(src: Path, installed: str | None) -> str:
    """The skill as it should be installed: the repo's text, in the installed
    file's line endings, so a CRLF copy isn't rewritten for its endings alone."""
    text = read_text(src).replace("\r\n", "\n")
    return text.replace("\n", detect_newline(installed)) if installed is not None else text


def skills_current(home: Path | None = None, skills_dir: Path = SKILLS_DIR) -> bool:
    """True when every installed skill file matches this checkout. False when
    the checkout has no skills (a sparse checkout, say): the rules point at them."""
    targets = skill_targets(home, skills_dir)
    if not targets:
        return False
    for src, dest in targets:
        old = read_text(dest)
        if old is None or old != skill_text(src, old):
            return False
    return True


def _real_path(dest: Path) -> Path | None:
    """Where a write to dest (<agent's folder>/skills/<name>/SKILL.md) really
    lands, when that folder or something in it is a link or junction that sends
    it somewhere else; None when it lands where it says."""
    above = dest.parents[2].parent           # links above the agent's folder are the person's own layout
    try:
        real = dest.resolve()
        expected = above.resolve() / dest.relative_to(above)
    except (OSError, ValueError):
        return None
    return real if real != expected else None


def install_skills(home: Path | None = None, skills_dir: Path = SKILLS_DIR, dry_run: bool = False,
                   yes: bool = False, inp=input, out=print) -> list[Path]:
    """Copy each skill's SKILL.md into place. Shows each change and asks first,
    like install(). Returns the paths that changed (or would change)."""
    targets = skill_targets(home, skills_dir)
    if not targets:
        out(f"[!!] No skills found in {skills_dir}. Is this a partial checkout? Nothing installed.")
        return []
    changed = []
    for src, dest in targets:
        old = read_text(dest)
        new = skill_text(src, old)
        if old == new:
            out(f"[ok] {dest}: skill already up to date.")
            continue
        real = _real_path(dest)
        if real is not None:
            out(f"Note: {dest} is reached through a link; the write (and any backup) lands in {real}.")
        show_diff(real or dest, old, new, out)
        if dry_run:
            changed.append(dest)
            continue
        if not yes and not ask_yes_no(f"Write this skill to {real or dest}?", inp, out):
            out(f"  Left {dest} as it was.")
            continue
        if read_text(dest) != old:
            out(f"  {dest} changed while you were deciding; left it as it is. Run this again.")
            continue
        if old is not None:
            out(f"Backed up {dest} to {backup(dest)}")
        if not write_text(dest, new):
            out(f"  {dest} changed while it was being written; left it as it is. Run this again.")
            continue
        changed.append(dest)
        out(f"Wrote skill to {dest}")
    if dry_run and changed:
        out("Dry run: no skill was written.")
    return changed


# ---------------------------------------------------------------- the approved change

def plan_id(home: Path | None = None) -> str | None:
    """An id for what the rules step would write now, or None when that's nothing.

    It covers each file's real path, what's there and what would replace it. For a
    rules file that's only the marked block, with LF line endings, as the preview
    shows it: the person's own text around it can change without a new preview.
    """
    skills = skill_targets(home)
    rules, version = RULES_FILE.read_text(encoding="utf-8"), checkout_version()
    writes = []
    for src, dest in skills:
        old = read_text(dest)
        new = skill_text(src, old)
        if old != new:
            writes.append([os.path.realpath(dest), old, new])
    for path in default_targets(home):
        try:
            old = read_text(path)
            block = find_block(old) if old is not None else None
        except ValueError as e:
            raise ValueError(f"Couldn't read the rules in {path}: {e}") from e
        if block_state(old, rules, version) in ("current", "newer"):
            continue
        now = old[block.start:block.end].replace("\r\n", "\n") if block else None
        writes.append([os.path.realpath(path), now, build_block(rules, "\n", version)])
    if not writes or not skills:             # without skills in the checkout, the step leaves the rules alone
        return None
    return hashlib.sha256(json.dumps(writes).encode("utf-8")).hexdigest()[:12]
