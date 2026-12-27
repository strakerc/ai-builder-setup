"""Merge this repo's allow / ask / deny rules into ~/.claude/settings.json
(or CLAUDE_CONFIG_DIR's, see agent_folders).

Why: in auto mode Claude Code refuses some setup commands outright (a push to
main, global installs) with no prompt to approve. Allow rules let those run;
ask rules keep force pushes and destructive git (reset --hard, clean,
branch -D, dropped stashes, gh repo delete) behind a prompt; deny rules stop
Claude from running the permissions step on itself.

The person runs this themselves. Claude doesn't change its own permissions,
so the runner refuses to write when it is started from inside Claude Code.

Run through the runner:  python machine_setup.py permissions [--dry-run]
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

from tools import agent_folders
from tools.file_writes import retry_locked

SHELL_TOOLS = ("Bash", "PowerShell")

# Commands Claude may run without a prompt, for both shell tools.
ALLOW_COMMANDS = [
    "git push *",
    "winget install *",
    "brew install *",
    "npm install -g *",
    "npm.cmd install -g *",
    "npx skills add *",
    "npx.cmd skills add *",
    "pwsh -NoProfile -ExecutionPolicy Bypass -File .\\windows\\install-core-apps.ps1 *",
    "python machine_setup.py *",
    "python3 machine_setup.py *",
    "py machine_setup.py *",
]

# Force pushes still ask first, even though "git push *" is allowed.
# Ask beats allow, so these win.
ASK_COMMANDS = [
    "git push --force*",
    "git push --force-with-lease*",
    "git push -f*",
    "git push * --force*",
    "git push * --force-with-lease*",
    "git push * -f*",
]

# Commands that throw away work or delete something for good. They ask rather
# than deny, so the person can still say yes, and auto mode can't approve
# them on its own. Like any Bash rule they match the command as Claude writes
# it, so an unusual spelling such as `git -C . reset --hard` gets past them.
ASK_COMMANDS += [
    "git reset --hard*",
    "git reset * --hard*",
    "git clean *",
    "git branch -D*",
    "git branch * -D*",
    # The long and split forms of -D: --delete --force, -d -f, and so on.
    "git branch --force*",
    "git branch * --force*",
    "git branch -f *",
    "git branch * -f *",
    "git stash drop*",
    "git stash clear*",
    "git checkout .",
    "git checkout -- *",
    # Paths from a commit or branch (`git checkout HEAD -- file`); a plain
    # branch switch has no ` -- ` and still runs without asking.
    "git checkout * -- *",
    "git restore *",
    "gh repo delete*",
]

# Claude must not run the permissions or hook step itself (deny beats allow);
# both write ~/.claude/settings.json.
# The runner also refuses to write when it sees it's inside Claude Code; these
# rules are the second line.
DENY_COMMANDS = [
    "python machine_setup.py permissions*",
    "python3 machine_setup.py permissions*",
    "py machine_setup.py permissions*",
    "python machine_setup.py * permissions*",
    "python3 machine_setup.py * permissions*",
    "py machine_setup.py * permissions*",
    "python machine_setup.py hook*",
    "python3 machine_setup.py hook*",
    "py machine_setup.py hook*",
    "python machine_setup.py * hook*",
    "python3 machine_setup.py * hook*",
    "py machine_setup.py * hook*",
    "pwsh -NoProfile -ExecutionPolicy Bypass -File .\\windows\\configure-claude-permissions.ps1*",
]

# Claude desktop app (Code tab) tools, by the names this laptop's Claude Code
# exposes: watch a pull request's CI, read other sessions, archive sessions.
# Archiving is undoable (there's an unarchive tool).
ALLOW_TOOLS = [
    "mcp__ccd_pr__get_status",
    "mcp__ccd_pr__set_monitor",
    "mcp__ccd_session_mgmt__list_sessions",
    "mcp__ccd_session_mgmt__get_session",
    "mcp__ccd_session_mgmt__search_session_transcripts",
    "mcp__ccd_session_mgmt__archive_session",
]


def wanted_rules() -> dict[str, list[str]]:
    def shell(cmds):
        return [f"{tool}({c})" for tool in SHELL_TOOLS for c in cmds]
    return {
        "allow": shell(ALLOW_COMMANDS) + list(ALLOW_TOOLS),
        "ask": shell(ASK_COMMANDS),
        "deny": shell(DENY_COMMANDS),
    }


def default_path(home: Path | None = None) -> Path:
    return agent_folders.claude_dir(home) / "settings.json"


def merge(settings: dict, rules: dict[str, list[str]] | None = None) -> tuple[dict, dict[str, list[str]]]:
    """Return (new settings, rules added per list). Never removes anything."""
    rules = rules or wanted_rules()
    new = json.loads(json.dumps(settings))  # deep copy
    perms = new.setdefault("permissions", {})
    if not isinstance(perms, dict):
        raise ValueError('"permissions" in settings.json is not an object')
    added: dict[str, list[str]] = {}
    for key, items in rules.items():
        current = perms.setdefault(key, [])
        if not isinstance(current, list):
            raise ValueError(f'"permissions.{key}" in settings.json is not a list')
        for r in items:
            if r not in current:
                current.append(r)
                added.setdefault(key, []).append(r)
    return new, added


def load(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"{path} is not valid JSON, so it was left alone: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"{path} doesn't hold a JSON object, so it was left alone")
    return data


def apply(path: Path | None = None, dry_run: bool = False, out=print) -> dict[str, list[str]]:
    path = path or default_path()
    settings = load(path)
    new, added = merge(settings)
    total = sum(len(v) for v in wanted_rules().values())
    if not added:
        out(f"[ok] {path} already has all {total} rules. Nothing to change.")
        return added
    out(f"Rules to add to {path}:")
    for key, items in added.items():
        for r in items:
            out(f"  + {key}: {r}")
    text = json.dumps(new, indent=2) + "\n"
    if dry_run:
        out("")
        out("Dry run: settings.json would become:")
        out(text.rstrip("\n"))
        out("Dry run: nothing was written.")
        return added
    return added if write(path, new, out, expected=settings) else {}


def write(path: Path, settings: dict, out=print, expected: dict | None = None) -> bool:
    """Back up settings.json if it exists, then replace it with the new settings.

    With expected (what the file held when the change was worked out), check
    it again after the backup, just before the replace, and write nothing if it
    changed in the meantime, for example in another window.
    """
    def unchanged() -> bool:
        if expected is None or load(path) == expected:
            return True
        out(f"{path} changed while this step was running, so nothing was written.")
        out("Run the step again to see the change against the file as it is now.")
        return False

    if not unchanged():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bak = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, bak)
        out(f"Backed up the old file to {bak}")
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(settings, indent=2) + "\n")
    if not unchanged():
        tmp.unlink()
        return False
    try:
        written = retry_locked(lambda: os.replace(tmp, path), unchanged)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    if not written:
        tmp.unlink(missing_ok=True)
        return False
    out(f"Wrote {path}. Start a new Claude session to pick it up.")
    return True
