"""Add a Claude Code session-start hook that says when a newer release is out.

The hook runs `machine_setup.py update --notify` when a Claude Code session
starts. That prints nothing unless a newer release of this setup is out, checks
GitHub at most once a day, and never changes anything. When it does print, the
line goes into Claude's context, so Claude can tell the person and offer to run
the update.

It goes into ~/.claude/settings.json, next to the permission rules, so like
the permissions step the person runs it themselves: the runner refuses to
write it from inside Claude Code.

Run through the runner:  python machine_setup.py hook [--dry-run] [--yes]
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
import time
from pathlib import Path

from tools import claude_permissions

REPO = Path(__file__).resolve().parent.parent
MARKS = ("machine_setup.py", "update --notify")   # both appear in our hook's command


def hook_command(python: str | None = None, repo: Path = REPO, windows: bool | None = None) -> str:
    # On Windows, forward slashes so Git Bash (Claude Code's shell there) reads
    # the paths. shlex.quote single-quotes each path, so $, backticks and
    # spaces stay literal in Git Bash and zsh alike.
    windows = (os.name == "nt") if windows is None else windows
    py, script = str(python or sys.executable), str(repo / "machine_setup.py")
    if windows:
        py, script = py.replace("\\", "/"), script.replace("\\", "/")
    return f"{shlex.quote(py)} {shlex.quote(script)} update --notify"


def merge(settings: dict, command: str) -> tuple[dict, bool]:
    """Return (new settings, changed). Replaces an older copy of this hook."""
    new = json.loads(json.dumps(settings))
    hooks = new.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError('"hooks" in settings.json is not an object')
    groups = hooks.setdefault("SessionStart", [])
    if not isinstance(groups, list):
        raise ValueError('"hooks.SessionStart" in settings.json is not a list')
    entry = {"type": "command", "command": command, "timeout": 30}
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
    out("It prints one line when a newer release of this setup is out, and nothing otherwise.")
    if dry_run:
        out("Dry run: nothing was written.")
        return True
    if not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left settings.json as it was.")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, bak)
        out(f"Backed up the old file to {bak}")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(new, indent=2) + "\n")
    out(f"Wrote {path}. Start a new Claude session to pick it up.")
    return True
