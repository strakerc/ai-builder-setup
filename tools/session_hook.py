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

from tools import claude_permissions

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
    base = os.environ.get("CODEX_HOME") if home is None else None
    return Path(base) / "hooks.json" if base else (home or Path.home()) / ".codex" / "hooks.json"


def merge(settings: dict, command: str, extra: dict | None = None) -> tuple[dict, bool]:
    """Return (new settings, changed). Replaces an older copy of this hook.

    Works on Claude's settings.json and Codex's hooks.json, which share the
    hooks -> SessionStart -> [{matcher, hooks: [...]}] shape. extra adds keys to
    the hook entry (Codex's commandWindows).
    """
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError('"hooks" in settings.json is not an object')
    groups = hooks.setdefault("SessionStart", [])
    if not isinstance(groups, list):
        raise ValueError('"hooks.SessionStart" in settings.json is not a list')
    entry = {"type": "command", "command": command, "timeout": 30, **(extra or {})}
    for g in groups:
        for h in g.get("hooks", []) if isinstance(g, dict) else []:
            if isinstance(h, dict) and all(m in str(h.get("command", "")) for m in MARKS):
                if h == entry:
                    return new, False
                h.clear()
                h.update(entry)
                return new, True
    groups.append({"matcher": "startup", "hooks": [entry]})
    return new, True


def apply(path: Path | None = None, dry_run: bool = False, yes: bool = False,
          inp=input, out=print, command: str | None = None) -> bool:
    from tools.install_rules import ask_yes_no
    path = path or claude_permissions.default_path()
    command = command or hook_command()
    settings = claude_permissions.load(path)
    new, changed = merge(settings, command)
    if not changed:
        out(f"[ok] {path} already has the update-check hook. Nothing to change.")
        return False
    out(f"Session-start hook to add to {path}:")
    out(f"  {command}")
    out("At most once a week, it prints one line when a newer release of this setup is out.")
    if dry_run:
        out("Dry run: nothing was written.")
        return True
    if not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left settings.json as it was.")
        return False
    return claude_permissions.write(path, new, out, expected=settings)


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
