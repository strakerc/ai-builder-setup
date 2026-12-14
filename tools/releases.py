"""Versions, release notes and updates for this setup.

The repo is released with release-please: every merge to main updates a
release PR, and merging that PR tags a release (vX.Y.Z), bumps version.txt and
adds a section to CHANGELOG.md.

This module tells people who already ran the setup that there's something new:

  python machine_setup.py update            show what changed, ask, then update
  python machine_setup.py update --yes      update without asking (for Claude, after
                                            the person said yes to a --dry-run)
  python machine_setup.py update --notify   one line if a newer release is out, or if
                                            this machine is behind its checkout
                                            (for the session-start hooks)

The setup's state (the version whose rules were last installed, and when the
last check ran) lives in ~/.ai-builder-setup/state.json.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from tools import machine_status

REPO = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO / "version.txt"
CHANGELOG = "CHANGELOG.md"
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
NOTIFY_EVERY = 24 * 60 * 60   # seconds between network checks from the hook
NOTIFY_FETCH_TIMEOUT = 10     # seconds; keeps a session start from hanging


def parse(v: str) -> tuple[int, int, int] | None:
    m = TAG.match(v if v.startswith("v") else "v" + v)
    return (int(m[1]), int(m[2]), int(m[3])) if m else None


def fmt(v: tuple[int, int, int]) -> str:
    return "v{}.{}.{}".format(*v)


def local_version(repo: Path = REPO) -> tuple[int, int, int] | None:
    try:
        return parse((repo / "version.txt").read_text(encoding="utf-8").strip())
    except OSError:
        return None


# ---------------------------------------------------------------- state

def state_path(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".ai-builder-setup" / "state.json"


def load_state(home: Path | None = None) -> dict:
    try:
        data = json.loads(state_path(home).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: dict, home: Path | None = None) -> None:
    path = state_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def record_rules_installed(home: Path | None = None, repo: Path = REPO) -> None:
    v = local_version(repo)
    if v is None:
        return
    state = load_state(home)
    state["rules_version"] = fmt(v)
    save_state(state, home)


# ---------------------------------------------------------------- git

def git(repo: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess | None:
    try:
        # No sign-in prompts and no stdin: a prompt would hold the session-start
        # hook open past its timeout. A public repo's fetch never needs one.
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout,
                              stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.SubprocessError):
        return None


def fetch_tags(repo: Path = REPO, timeout: int = 30) -> bool:
    r = git(repo, "fetch", "--quiet", "--tags", "origin", timeout=timeout)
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


def worktree_clean(repo: Path = REPO) -> bool:
    r = git(repo, "status", "--porcelain")
    return bool(r and r.returncode == 0 and not r.stdout.strip())


def ignored_files_in_the_way(target: str, repo: Path = REPO) -> list[str]:
    """Ignored files here that the release would start tracking, which a fast-forward overwrites."""
    changed = git(repo, "diff", "--name-only", "HEAD", target)
    ignored = git(repo, "ls-files", "--others", "--ignored", "--exclude-standard")
    if not changed or changed.returncode != 0 or not ignored or ignored.returncode != 0:
        return []
    return sorted(set(changed.stdout.splitlines()) & set(ignored.stdout.splitlines()))


def current_branch(repo: Path = REPO) -> str:
    r = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    return r.stdout.strip() if r and r.returncode == 0 else ""


# ---------------------------------------------------------------- commands

def notify(repo: Path = REPO, home: Path | None = None, now: float | None = None,
           out=print, dry_run: bool = False, fetch=None, status=None) -> int:
    """Print one line when a newer release is out, or else when something this
    machine set up (rules, hooks, permissions) is older than the checkout.
    Quiet otherwise; never fails.

    Tries GitHub at most once a day, whether or not the try works, so an
    offline machine doesn't wait on a fetch at every session start. A dry run
    fetches nothing and writes no state; it reports from the tags already here.
    """
    fetch = fetch or (lambda r: fetch_tags(r, timeout=NOTIFY_FETCH_TIMEOUT))
    now = time.time() if now is None else now
    state = load_state(home)
    try:
        last = float(state.get("last_check", 0))
    except (TypeError, ValueError):
        last = 0.0
    if not dry_run and now - last >= NOTIFY_EVERY:
        state["last_check"] = now   # record the attempt first, even if the fetch fails
        try:
            save_state(state, home)
        except OSError:
            pass
        fetch(repo)
    have, latest = local_version(repo), latest_tag(repo)
    if have and latest and latest > have:
        out(f"Straker's AI builder setup {fmt(latest)} is out (this machine has {fmt(have)}). "
            f"To see what changed and update, run: {machine_status.PY} machine_setup.py update  (in {repo}). "
            f"Claude: run it with --dry-run, show the person the notes, and run update --yes "
            f"only after they say yes.")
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
        out(f"Couldn't start the rules step ({e}). Run it yourself: python machine_setup.py rules")
        return 1
    if r.returncode != 0:
        out("The rules step didn't finish. Run it again any time: python machine_setup.py rules")
    return r.returncode


def run_new_status(repo: Path = REPO, out=print, run=subprocess.run) -> int:
    """List what's behind on this machine, using the code just pulled (it may check more)."""
    try:
        return run([sys.executable, str(repo / "machine_setup.py"), "update", "--status"], cwd=str(repo)).returncode
    except OSError as e:
        out(f"Couldn't list what's left to do ({e}). Run: python machine_setup.py check")
        return 1


def status(repo: Path = REPO, home: Path | None = None, out=print) -> int:
    machine_status.report(machine_status.todos(home), repo, out)
    return 0


def update(repo: Path = REPO, dry_run: bool = False, yes: bool = False, inp=input, out=print,
           install_rules=None, show_status=None, home: Path | None = None, to: str | None = None) -> int:
    """Show what's new since this checkout's version, ask, then fast-forward to it.

    Then the rules step and the list of anything else on this machine that's
    behind. With yes (Claude, after the person said yes to a dry run) it doesn't
    ask about the update, and runs the rules step as a dry run, since the rules
    change needs its own yes. yes needs `to`, the version the dry run showed,
    so a release published after the person's yes isn't installed unseen."""
    py = machine_status.PY
    pinned = parse(to) if to else None
    if to and pinned is None:
        out(f"'{to}' isn't a version like v1.4.0. Nothing was changed.")
        return 1
    if yes and pinned is None and not dry_run:
        out("update --yes needs the version the person said yes to, as --to vX.Y.Z (the dry run")
        out("prints it). Nothing was changed.")
        return 1
    have = local_version(repo)
    out(f"This checkout is {fmt(have) if have else 'unversioned'}. Checking GitHub for releases...")
    if not fetch_tags(repo):
        out("Couldn't reach GitHub (git fetch failed). Nothing was changed.")
        return 1
    latest = latest_tag(repo)
    if latest is None:
        out("No releases have been published yet. Nothing to update.")
        return 0
    if pinned is not None:
        found = git(repo, "rev-parse", "--verify", "--quiet", f"refs/tags/{fmt(pinned)}^{{commit}}")
        if not found or found.returncode != 0:
            out(f"There's no release {fmt(pinned)}. Nothing was changed.")
            return 1
        latest = pinned
    if have is not None and latest <= have:
        out(f"You're on the latest release ({fmt(have)}).")
        out("")
        return status(repo, home, out) if show_status is None else show_status()

    notes = notes_between(changelog_at(latest, repo), have, latest)
    out("")
    out(f"What's new in {fmt(latest)}:" if have is None else f"What changed from {fmt(have)} to {fmt(latest)}:")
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
    in_the_way = ignored_files_in_the_way(fmt(latest), repo)
    if in_the_way:
        out(f"{fmt(latest)} adds files you have here as ignored files, and updating would overwrite them:")
        for f in in_the_way:
            out(f"  {f}")
        out("Move them somewhere else, then run update again. Nothing was changed.")
        return 1
    if dry_run:
        out(f"Dry run: would fast-forward main to {fmt(latest)}, then offer to refresh the rules")
        out("and list anything else on this machine to redo.")
        out(f"Claude: show the person these notes, and after their yes run: "
            f"{py} machine_setup.py update --yes --to {fmt(latest)}")
        return 0

    from tools.install_rules import ask_yes_no  # same y/n prompt as the rules step
    if not yes and not ask_yes_no(f"Update this checkout to {fmt(latest)}?", inp, out):
        out("Left it as it was. Run update again any time.")
        return 0
    r = git(repo, "merge", "--ff-only", fmt(latest))
    if not r or r.returncode != 0:
        out("Couldn't fast-forward main to the release, so nothing was changed:")
        out((r.stderr if r else "git didn't run").strip())
        return 1
    out(f"Updated to {fmt(latest)}.")
    out("")
    if yes:
        out("The working rules may have changed. Here's the change, as a dry run:")
    else:
        out("The working rules may have changed. Here's the rules step, which asks before writing:")
    # Run the rules step and the status list from the files just pulled, in new
    # processes. This process still has the old version's code loaded, so
    # running them in-process would skip anything the new release added.
    (install_rules or (lambda: run_new_rules_step(repo, out, dry_run=yes)))()
    if yes:
        out(f"Claude: show the person this change, and after their yes run: {py} machine_setup.py rules --yes")
    out("")
    (show_status or (lambda: run_new_status(repo, out)))()
    out("")
    out(f"New tools, if any, show up in: {py} machine_setup.py check")
    return 0
