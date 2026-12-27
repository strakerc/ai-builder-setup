"""An optional hook that reminds agents to use names, not bare codes, with every message.

The working rules already say to name things in words, but one line in a long
file is easily missed. This hook adds that one line next to each message the
person sends, in Claude Code (~/.claude/settings.json) and, if it's set up, in
Codex (~/.codex/hooks.json). Both add what a UserPromptSubmit hook prints to the
agent's context. It reads nothing, sends nothing, and costs that line each time.

Both tools take exit code 2 from this hook as "block this message", and Python
exits with 2 when it can't open a script. So every form below ends quietly when
this file is gone, or the person couldn't send anything.

Run through the runner:  python machine_setup.py names-hook [--dry-run] [--yes]
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = "tools/names_hook.py"
OWNER_MARK = "--from-ai-builder-setup-names"
EVENT = "UserPromptSubmit"
REMINDER = ("Reminder: name things in words. Say what a PR, issue, commit, option or step is, "
            "never only its number, id or code.")


def claude_entry(python: str | None = None, repo: Path = REPO) -> dict:
    from tools import hook_entry
    return hook_entry.exec_entry(repo / SCRIPT, [OWNER_MARK], 10, python, if_there=True)


def hook_command(python: str | None = None, repo: Path = REPO) -> str:
    """The hook as a line for a POSIX shell (Codex off Windows, and an older Claude Code)."""
    py, script = str(python or sys.executable).replace("\\", "/"), (repo / SCRIPT).as_posix()
    return f"{shlex.quote(py)} {shlex.quote(script)} {OWNER_MARK} || exit 0"


def codex_windows_command(python: str | None = None, repo: Path = REPO) -> str:
    """The same for Codex on Windows, where hooks run in PowerShell."""
    py, script = (str(p).replace("\\", "/").replace("'", "''") for p in (python or sys.executable, repo / SCRIPT))
    return f"& '{py}' '{script}' {OWNER_MARK}; exit 0"


def apply(claude: Path | None = None, codex: Path | None = None, dry_run: bool = False, yes: bool = False,
          inp=input, out=print, command: str | None = None) -> None:
    """Show the hook, ask once, and add it for each agent that's set up."""
    from tools import claude_permissions, hook_entry, session_hook
    from tools.install_rules import ask_yes_no
    claude, codex = claude or claude_permissions.default_path(), codex or session_hook.codex_path()
    chosen = command or hook_entry.choose(claude_entry(), hook_command(), out)
    writes = []
    for path, hook, extra in ((claude, chosen, None),
                              (codex, hook_command(), {"commandWindows": codex_windows_command()})):
        if path == codex and not codex.parent.is_dir():
            out(f"[skip] No {codex.parent} here, so Codex isn't set up; no Codex hook added.")
            continue
        old = claude_permissions.load(path)
        entry = hook if isinstance(hook, dict) else {"type": "command", "command": hook, "timeout": 10}
        new, changed = session_hook.merge(old, entry, extra, event=EVENT, marks=(OWNER_MARK,), matcher=None)
        if changed:
            writes.append((path, old, new, entry, extra))
        else:
            out(f"[ok] {path} already has the names reminder. Nothing to change.")
    for path, _old, _new, entry, extra in writes:
        out(f"Hook to add to {path}, run with each message you send:")
        out(f"  {hook_entry.show(entry)}")
        if extra:
            out(f"  (on Windows: {extra['commandWindows']})")
    if writes:
        out(f'It gives the agent this line each time: "{REMINDER}"')
    if dry_run:
        out("Dry run: nothing was written.")
        return
    if writes and not yes and not ask_yes_no("Add it?", inp, out):
        out("  Left your settings as they were.")
        return
    for path, old, new, _entry, _extra in writes:
        said = out if path == claude else (lambda m: out(m.replace("Claude session", "Codex session")))
        if claude_permissions.write(path, new, said, expected=old) and path == codex:
            out("Codex skips new hooks until you trust them: run `codex` in a terminal (the Codex CLI, not the")
            out("ChatGPT or Codex desktop app), type /hooks and trust this one.")
    if not command:
        hook_entry.remember(chosen)


if __name__ == "__main__":
    print(REMINDER)
