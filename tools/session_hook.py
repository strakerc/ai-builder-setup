"""Add session-start hooks (Claude Code and Codex) that say when a newer release is out.

The hook runs `machine_setup.py update --notify` when a Claude Code session
starts. That checks at most once a week, prints nothing unless a newer release
of this setup is out or this machine is behind its checkout, and never changes
anything. When it does print, the
line goes into Claude's context, so Claude can tell the person and offer to run
the update.

It goes into ~/.claude/settings.json, next to the permission rules, so like
the permissions step the person runs it themselves: the runner refuses to
write it from inside Claude Code.

Codex reads the same kind of hook from ~/.codex/hooks.json (plain stdout is
added to its context too). Codex skips a new or changed hook until the person
trusts it with /hooks, so the step says so after writing it.

Run through the runner:  python machine_setup.py hook [--dry-run] [--yes]
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

from tools import agent_folders, claude_permissions, hook_entry

REPO = Path(__file__).resolve().parent.parent
MARKS = ("machine_setup.py", "update --notify")   # both appear in our hook's command


def hook_command(python: str | None = None, repo: Path = REPO, windows: bool | None = None) -> str:
    # On Windows, forward slashes so Git Bash (Claude Code's shell there) reads
    # the paths. shlex.quote single-quotes each path, so $, backticks and
    # spaces stay literal in Git Bash and zsh alike.
    windows = (os.name == "nt") if windows is None else windows
    py, script = str(python or sys.executable), (repo / "machine_setup.py").as_posix()
    if windows:
        py = py.replace("\\", "/")
    return f"{shlex.quote(py)} {shlex.quote(script)} update --notify"


def claude_entry(python: str | None = None, repo: Path = REPO) -> dict:
    """The hook for Claude Code, started without a shell (see hook_entry)."""
    return hook_entry.exec_entry(repo / "machine_setup.py", ["update", "--notify"], 30, python)


def codex_windows_command(python: str | None = None, repo: Path = REPO) -> str:
    """The same command for Codex on Windows, where hooks run in PowerShell.

    PowerShell needs the call operator (&) to run a quoted path; single quotes
    keep $ and backticks literal (a ' inside is doubled).
    """
    def q(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"
    py = str(python or sys.executable).replace("\\", "/")
    script = (repo / "machine_setup.py").as_posix()
    return f"& {q(py)} {q(script)} update --notify"


def codex_path(home: Path | None = None) -> Path:
    return agent_folders.codex_dir(home) / "hooks.json"


def merge(settings: dict, hook: dict | str, extra: dict | None = None, event: str = "SessionStart",
          marks: tuple[str, ...] = MARKS, matcher: str | None = "startup") -> tuple[dict, bool]:
    """Return (new settings, changed). Replaces an older copy of this hook.
    hook is a whole entry, or the command of one that runs in a shell.

    Works on Claude's settings.json and Codex's hooks.json, which share the
    hooks -> SessionStart -> [{matcher, hooks: [...]}] shape. extra adds keys to
    the hook entry (Codex's commandWindows). event, marks and matcher are for the
    names reminder, which goes in the same way under another event.
    """
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError('"hooks" in settings.json is not an object')
    groups = hooks.setdefault(event, [])
    if not isinstance(groups, list):
        raise ValueError(f'"hooks.{event}" in settings.json is not a list')
    entry = hook if isinstance(hook, dict) else {"type": "command", "command": hook, "timeout": 30}
    entry = {**entry, **(extra or {})}
    before = json.dumps(groups, sort_keys=True)
    placed = False
    for g in list(groups):
        if not (isinstance(g, dict) and isinstance(g.get("hooks"), list)):
            continue
        kept = []
        for h in g["hooks"]:
            if isinstance(h, dict) and all(m in hook_entry.text(h) for m in marks):
                if placed:
                    continue             # a second copy, from an older version or another checkout
                h, placed = entry, True
            kept.append(h)
        if g["hooks"] and not kept:
            groups.remove(g)
        g["hooks"] = kept
    if not placed:
        groups.append({**({"matcher": matcher} if matcher else {}), "hooks": [entry]})
    return new, json.dumps(groups, sort_keys=True) != before


def apply(path: Path | None = None, dry_run: bool = False, yes: bool = False,
          inp=input, out=print, command: str | None = None) -> bool:
    from tools.install_rules import ask_yes_no
    path = path or claude_permissions.default_path()
    hook = command or hook_entry.choose(claude_entry(), hook_command(), out)
    settings = claude_permissions.load(path)
    new, changed = merge(settings, hook)
    if not changed:
        out(f"[ok] {path} already has the update-check hook. Nothing to change.")
        if not command and not dry_run:
            hook_entry.remember(hook)
        return False
    out(f"Session-start hook to add to {path}:")
    out(f"  {hook if isinstance(hook, str) else hook_entry.show(hook)}")
    out("At most once a week, it prints one line when a newer release of this setup is out.")
    if dry_run:
        out("Dry run: nothing was written.")
        return True
    if not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left settings.json as it was.")
        return False
    if not claude_permissions.write(path, new, out, expected=settings):
        return False
    if not command:
        hook_entry.remember(hook)
    return True


def apply_codex(path: Path | None = None, dry_run: bool = False, yes: bool = False,
                inp=input, out=print, command: str | None = None,
                command_windows: str | None = None) -> bool:
    """Add the same check to Codex's ~/.codex/hooks.json. Skipped without Codex."""
    from tools.install_rules import ask_yes_no
    path = path or codex_path()
    if not path.parent.is_dir():
        out(f"[skip] No {path.parent} here, so Codex isn't set up; no Codex hook added.")
        return False
    command = command or hook_command()
    extra = {"commandWindows": command_windows or codex_windows_command()}
    current = claude_permissions.load(path)
    new, changed = merge(current, command, extra)
    if not changed:
        out(f"[ok] {path} already has the update-check hook. Nothing to change.")
        return False
    out(f"Codex session-start hook to add to {path}:")
    out(f"  {command}")
    out(f"  (on Windows: {extra['commandWindows']})")
    if dry_run:
        out("Dry run: nothing was written.")
        return True
    if not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left hooks.json as it was.")
        return False
    if not claude_permissions.write(path, new, out=lambda m: out(m.replace("Claude session", "Codex session")),
                                    expected=current):
        return False
    out("Codex skips new hooks until you trust them: run `codex` in a terminal (the Codex CLI, not the")
    out("ChatGPT or Codex desktop app), type /hooks and trust this one.")
    return True
