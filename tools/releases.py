"""Versions, release notes and updates for this setup.

The repo is released with release-please: every merge to main updates a
release PR, and merging that PR tags a release (vX.Y.Z), bumps version.txt and
adds a section to CHANGELOG.md.

This module tells people who already ran the setup that there's something new:

  python machine_setup.py update            show what changed, ask, then update
  python machine_setup.py update --yes      update without asking (for Claude, after
                                            the person said yes to a --dry-run)
  python machine_setup.py update --notify   one line if a newer release is out, or if
                                            this machine is behind its checkout,
                                            at most once a week (for the
                                            session-start hooks)

The setup's state (the version whose rules were last installed, the last version
whose release notes were shown, and when the last check ran) lives in
~/.ai-builder-setup/state.json.
"""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tools import file_writes, leftovers, machine_status

REPO = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO / "version.txt"
CHANGELOG = "CHANGELOG.md"
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
# The references release-please puts at the end of a bullet: ([#35](url)) ([093d518](url)), closes [#12](url)
_REF = r"\[(?:[\w./-]*#\d+|[0-9a-f]{7,40})\]\([^)\s]*\)"
TRAILING_REFS = re.compile(rf"(?:\s+\({_REF}\)|,\s+(?:closes|refs)(?:,?\s+{_REF})+)+\s*$")
NOTIFY_EVERY = 7 * 24 * 60 * 60   # seconds between the hook's checks, and so its notices
NOTIFY_FETCH_TIMEOUT = 10         # seconds; keeps a session start from hanging


def parse(v: str) -> tuple[int, int, int] | None:
    m = TAG.match(v if v.startswith("v") else "v" + v)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def fmt(v: tuple[int, int, int]) -> str:
    return "v{}.{}.{}".format(*v)


def local_version(repo: Path = REPO) -> tuple[int, int, int] | None:
    try:
        return parse((repo / "version.txt").read_text(encoding="utf-8-sig").strip())
    except (OSError, ValueError):   # ValueError covers a file saved in another encoding
        return None


# ---------------------------------------------------------------- state

def state_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".ai-builder-setup" / "state.json"


def load_state(home: Path | None = None) -> dict:
    try:
        data = json.loads(state_path(home).read_text(encoding="utf-8-sig"))   # -sig: PowerShell 5.1 adds a BOM
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict, home: Path | None = None) -> None:
    path = state_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not file_writes.write_text(path, json.dumps(state, indent=2) + "\n"):
        raise OSError(f"{path} was being changed by another program")


def record_rules_installed(home: Path | None = None, repo: Path = REPO) -> None:
    v = local_version(repo)
    if v is None:
        return
    state = load_state(home)
    state["rules_version"] = fmt(v)
    state.setdefault("notes_version", fmt(v))   # a fresh setup has seen everything up to here
    save_state(state, home)


def notes_seen(home: Path | None = None) -> tuple[int, int, int] | None:
    """The last version whose release notes were shown here, or else whose rules
    were installed. None when neither is usable."""
    state = load_state(home)
    for key in ("notes_version", "rules_version"):
        try:
            v = parse(state.get(key))
        except (AttributeError, TypeError, ValueError):
            continue
        if v:
            return v
    return None


def remember_notes(v: tuple[int, int, int], home: Path | None = None) -> None:
    """Note that the release notes up to v were shown. Never goes back to an older version."""
    v = max(v, notes_seen(home) or v)
    state = load_state(home)
    state["notes_version"] = fmt(v)
    try:
        save_state(state, home)
    except OSError:   # the worst case is showing the same notes again
        pass


# ---------------------------------------------------------------- git

def git(repo: Path, *args: str, timeout: int = 30,
        interactive: bool = False) -> subprocess.CompletedProcess | None:
    """Run git in repo. None if it couldn't run or took longer than timeout.

    Output goes to temporary files, not pipes: a credential helper that
    outlives a killed git can hold a pipe open, and reading it would wait past
    the timeout. Unless interactive, git gets no stdin and may not prompt for
    a sign-in, so it can't hold the session-start hook open either.
    """
    env = None if interactive else {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        with tempfile.TemporaryFile() as o, tempfile.TemporaryFile() as e:
            proc = subprocess.run(["git", "-C", str(repo), *args], stdout=o, stderr=e, timeout=timeout,
                                  stdin=None if interactive else subprocess.DEVNULL, env=env)
            o.seek(0)
            e.seek(0)
            return subprocess.CompletedProcess(proc.args, proc.returncode,
                                               o.read().decode("utf-8", "replace"),
                                               e.read().decode("utf-8", "replace"))
    except (OSError, subprocess.SubprocessError):
        return None


def fetch_tags(repo: Path = REPO, timeout: int = 30, interactive: bool = False) -> bool:
    r = git(repo, "fetch", "--quiet", "--tags", "origin", timeout=timeout, interactive=interactive)
    return bool(r and r.returncode == 0)


def latest_tag(repo: Path = REPO) -> tuple[int, int, int] | None:
    r = git(repo, "tag", "--list", "v*")
    if not r or r.returncode != 0:
        return None
    versions = [v for v in (parse(t.strip()) for t in r.stdout.splitlines()) if v]
    return max(versions) if versions else None


def changelog_at(tag: tuple[int, int, int], repo: Path = REPO) -> str:
    r = git(repo, "show", f"{fmt(tag)}:{CHANGELOG}")
    return r.stdout if r and r.returncode == 0 else ""


def notes_between(changelog: str, have: tuple[int, int, int] | None,
                  latest: tuple[int, int, int]) -> str:
    """The CHANGELOG sections newer than `have`, up to and including `latest`.

    release-please writes one section per release, headed `## [1.2.0](...)`
    or `## 1.2.0`.
    """
    head = re.compile(r"^##\s+\[?(\d+\.\d+\.\d+)\]?", re.M)
    marks = list(head.finditer(changelog))
    keep = []
    for i, m in enumerate(marks):
        v = parse(m[1])
        if v is None or v > latest or (have is not None and v <= have):
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(changelog)
        keep.append(changelog[m.start():end].strip())
    return "\n\n".join(keep)


def readable(notes: str) -> str:
    """CHANGELOG sections as plain text for a terminal: no Markdown headings, and
    no scope or issue and commit links around each bullet. Anything else stays."""
    lines = []
    for line in notes.splitlines():
        if m := re.match(r"##\s+\[?(\d+\.\d+\.\d+)\]?(?:\([^)]*\))?(.*)", line):
            line = f"v{m[1]}{m[2]}"
        elif m := re.match(r"###+\s+(.+)", line):
            line = f"{m[1].rstrip()}:"
        elif m := re.match(r"(\s*)[*-]\s+(?:\*\*[^*]+:\*\*\s+)?(.*)", line):
            line = f"{m[1]}- {TRAILING_REFS.sub('', m[2])}"
        # Only whole entities: html.unescape alone also changes the &lt in a link's ?a=1&lt=2.
        lines.append(re.sub(r"&#?\w+;", lambda e: html.unescape(e[0]), line))
    return re.sub(r"\n(?:[ \t]*\n)+", "\n\n", "\n".join(lines))


def worktree_clean(repo: Path = REPO) -> bool:
    r = git(repo, "status", "--porcelain")
    return bool(r and r.returncode == 0 and not r.stdout.strip())


def current_branch(repo: Path = REPO) -> str:
    r = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    return r.stdout.strip() if r and r.returncode == 0 else ""


# ---------------------------------------------------------------- commands

def notify(repo: Path = REPO, home: Path | None = None, now: float | None = None,
           out=print, dry_run: bool = False, fetch=None, status=None, weekly: bool = True) -> int:
    """Print one line when a newer release is out, or else when something this
    machine set up (rules, hooks, permissions) is older than the checkout.
    Quiet otherwise; never fails.

    Looks, and so speaks, at most once a week, counted from the last look
    whether or not it reached GitHub: this repo can release several times a
    day, and an offline machine shouldn't wait on a fetch at every session
    start. weekly=False (for `check`, which the person ran) looks every time
    and leaves the hook's week alone. A dry run always reports, from the tags
    already here; it fetches nothing and writes no state.
    """
    fetch = fetch or (lambda r: fetch_tags(r, timeout=NOTIFY_FETCH_TIMEOUT))
    now = time.time() if now is None else now
    if weekly and not dry_run:
        state = load_state(home)
        try:
            last = float(state.get("last_check", 0))
        except (TypeError, ValueError):
            last = 0.0
        if 0 <= now - last < NOTIFY_EVERY:   # a date in the future (the clock changed) doesn't count
            return 0
        state["last_check"] = now   # claim the week first, so a failed look uses it up too
        try:
            save_state(state, home)
        except OSError:
            pass
    if not dry_run:
        fetch(repo)
    try:
        have, latest = local_version(repo), latest_tag(repo)
    except Exception:   # a session start must never fail over this
        have = latest = None
    if have and latest and latest > have:
        out(f"Straker's AI builder setup {fmt(latest)} is out (this machine has {fmt(have)}). "
            f"To see what changed and update, run: {machine_status.PY} machine_setup.py update  (in {repo}). "
            f"Claude: run it with --dry-run, show the person the notes, and only after they say yes "
            f"run the `update --yes --to ...` line the dry run prints.")
        return 0
    try:
        behind = (status or machine_status.todos)(home)
    except Exception:   # a session start must never fail over this
        behind = []
    if behind:
        out(machine_status.one_line(behind, repo))
    return 0


def run_new_rules_step(repo: Path = REPO, out=print, run=subprocess.run, dry_run: bool = False) -> int:
    """Run `machine_setup.py rules` from the checkout as it is now on disk."""
    try:
        r = run([sys.executable, str(repo / "machine_setup.py"), "rules", *(["--dry-run"] if dry_run else [])],
                cwd=str(repo))
    except OSError as e:
        out(f"Couldn't start the rules step ({e}). Run it yourself: {machine_status.PY} machine_setup.py rules")
        return 1
    if r.returncode != 0:
        out(f"The rules step didn't finish. Run it again any time: {machine_status.PY} machine_setup.py rules")
    return r.returncode


def run_new_status(repo: Path = REPO, out=print, run=subprocess.run) -> int:
    """List what's behind on this machine, using the code just pulled (it may check more)."""
    try:
        return run([sys.executable, str(repo / "machine_setup.py"), "update", "--status"], cwd=str(repo)).returncode
    except OSError as e:
        out(f"Couldn't list what's left to do ({e}). Run: {machine_status.PY} machine_setup.py update --status")
        return 1


def run_new_offers(repo: Path = REPO, out=print, run=subprocess.run, list_only: bool = False,
                   dry_run: bool = False) -> int:
    """Offer missing tools, using the catalog and code just pulled."""
    try:
        return run([sys.executable, str(repo / "machine_setup.py"), "update", "--offer",
                    *(["--list"] if list_only else []), *(["--dry-run"] if dry_run else [])],
                   cwd=str(repo)).returncode
    except OSError as e:
        out(f"Couldn't offer new tools ({e}). Run: {machine_status.PY} machine_setup.py check")
        return 1


def status(repo: Path = REPO, home: Path | None = None, out=print) -> int:
    items = machine_status.todos(home)
    machine_status.report(items, repo, out)
    leftovers.report(leftovers.find(home), out)
    return 1 if any(t.failed for t in items) else 0


def update(repo: Path = REPO, dry_run: bool = False, yes: bool = False, inp=input, out=print,
           install_rules=None, show_status=None, home: Path | None = None, to: str | None = None,
           commit: str | None = None, offer=None) -> int:
    """Show what's new since the notes last shown here (or this checkout's version,
    if that's older), ask, then fast-forward to it. A checkout someone already
    pulled to the latest release still gets the notes they haven't seen.

    Then the rules step, the list of anything else on this machine that's
    behind, and an offer of the tools it doesn't have that weren't declined. With yes (Claude, after the person said yes to a dry run) it doesn't
    ask about the update, and runs the rules step as a dry run, since the rules
    change needs its own yes. yes needs `to` and `commit`, the release and
    commit the dry run showed, so nothing the person didn't see is installed:
    not a release published after their yes, nor a tag moved since."""
    py = machine_status.PY
    pinned = parse(to) if to else None
    if to and pinned is None:
        out(f"'{to}' isn't a version like v1.4.0. Nothing was changed.")
        return 1
    if yes and not dry_run and (pinned is None or not commit):
        out("update --yes needs the release and commit the person said yes to, as")
        out("--to vX.Y.Z --commit SHA (the dry run prints the whole line). Nothing was changed.")
        return 1
    have = local_version(repo)
    out(f"This checkout is {fmt(have) if have else 'unversioned'}. Checking GitHub for releases...")
    if not fetch_tags(repo, interactive=not yes):
        out("Couldn't reach GitHub (git fetch failed). Nothing was changed.")
        return 1
    latest = latest_tag(repo)
    seen = notes_seen(home)
    if pinned is not None:
        found = git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{fmt(pinned)}^{{commit}}")
        if not found or found.returncode != 0:
            out(f"There's no release {fmt(pinned)}. Nothing was changed.")
            return 1
        target_sha = found.stdout.strip()
        if commit and not target_sha.startswith(commit.lower()):
            out(f"{fmt(pinned)} now points at {target_sha[:12]}, not the {commit[:12]} that was approved.")
            out("Nothing was changed. Run update --dry-run again and show the person the new notes.")
            return 1
        if have is not None and pinned <= have:
            out(f"This checkout is already on {fmt(have)}, so there's nothing to update to {fmt(pinned)}.")
            return 0
        latest = pinned
    elif latest is None:
        out("No releases have been published yet. Nothing to update.")
        return 0
    if have is not None and latest <= have:
        out(f"You're on the latest release ({fmt(have)}).")
        out("")
        unseen = readable(notes_between(changelog_at(have, repo), seen, have)) if seen and seen < have else ""
        if unseen:
            out(f"What changed since you last looked ({fmt(seen)} to {fmt(have)}):")
            out(unseen)
            out("")
            if not dry_run:
                remember_notes(have, home)
        status_code = status(repo, home, out) if show_status is None else show_status()
        out("")
        offer_code = (offer or (lambda: run_new_offers(repo, out, list_only=yes, dry_run=dry_run)))()
        return 1 if (status_code or offer_code) else 0
    target = git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{fmt(latest)}^{{commit}}")
    if not target or target.returncode != 0:
        out(f"Couldn't read the commit for {fmt(latest)}. Nothing was changed.")
        return 1
    sha = target.stdout.strip()

    since = min(have, seen or have) if have else None
    notes = readable(notes_between(changelog_at(latest, repo), since, latest))
    out("")
    out(f"What's new in {fmt(latest)}:" if since is None else f"What changed from {fmt(since)} to {fmt(latest)}:")
    out(notes or "(no release notes found)")
    out("")

    if not worktree_clean(repo):
        out("This checkout has changes of its own, so it wasn't updated. Commit or stash them,")
        out("then run update again.")
        return 1
    branch = current_branch(repo)
    if branch != "main":
        out(f"This checkout is on '{branch}', not main, so it wasn't updated. Switch to main first.")
        return 1
    if dry_run:
        out(f"Dry run: would fast-forward main to {fmt(latest)}, then offer to refresh the rules,")
        out("list anything else on this machine to redo, and offer tools it doesn't have.")
        out(f"Claude: show the person these notes, and after their yes run: "
            f"{py} machine_setup.py update --yes --to {fmt(latest)} --commit {sha}")
        return 0

    from tools.install_rules import ask_yes_no  # same y/n prompt as the rules step
    if not yes and not ask_yes_no(f"Update this checkout to {fmt(latest)}?", inp, out):
        out("Left it as it was. Run update again any time.")
        return 0
    # --no-overwrite-ignore: git itself refuses to replace an ignored local
    # file the release adds (any case, file or folder), and changes nothing.
    r = git(repo, "merge", "--ff-only", "--no-overwrite-ignore", sha, interactive=True)
    if not r or r.returncode != 0:
        out("Couldn't fast-forward main to the release, so nothing was changed:")
        out((r.stderr if r else "git didn't run").strip())
        out("If git names files that would be overwritten, move them somewhere else and run update again.")
        return 1
    out(f"Updated to {fmt(latest)}.")
    remember_notes(latest, home)   # before the rules step, a new process that writes the same file
    out("")
    if yes:
        out("The working rules may have changed. Here's the change, as a dry run:")
    else:
        out("The working rules may have changed. Here's the rules step, which asks before writing:")
    # Run the rules step and the status list from the files just pulled, in new
    # processes. This process still has the old version's code loaded, so
    # running them in-process would skip anything the new release added.
    rules_code = (install_rules or (lambda: run_new_rules_step(repo, out, dry_run=yes)))()
    if yes:
        if rules_code:
            out(f"Claude: the rules preview didn't finish, so there's nothing to approve yet. Tell the person,")
            out(f"and once it's fixed run {py} machine_setup.py rules --dry-run and show them that.")
        else:
            out("Claude: if the preview ends with a `rules --yes --plan ...` line, show the person the change")
            out("and run that line only after they say yes. Without that line there's nothing to write.")
    out("")
    status_code = (show_status or (lambda: run_new_status(repo, out)))()
    out("")
    offer_code = (offer or (lambda: run_new_offers(repo, out, list_only=yes)))()
    return 1 if (rules_code or status_code or offer_code) else 0
