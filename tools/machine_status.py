"""What on this machine is older than this checkout, and the command that brings it up to date.

A release can change more than the files in the checkout: the working rules
and skills (copied into ~/.claude and ~/.codex), the permission rules and the
hooks (written into settings files). Pulling the release updates none of
those, so after an update this lists each one that's behind, with who runs the
fix (Claude can run the rules step after the person's yes; the person runs the
settings steps themselves) and where.

It only reports things this machine already set up: a hook that was never
added isn't listed, but one that was added and has since changed is. Nothing
here writes anything.

Used by `update` (at the end), `check` (at the end) and `update --notify`
(one line at session start).
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path

from tools import claude_permissions, install_rules, merge_hook, session_hook

CODEX_TRUST = ("then trust it in the Codex CLI: run `codex` in a terminal and type /hooks "
               "(the ChatGPT and Codex desktop apps don't have /hooks)")


@dataclass
class Todo:
    name: str        # short name, for the one-line session-start notice
    what: str        # what's behind
    command: str     # the machine_setup.py step that fixes it
    person: bool     # True: the person runs it in their own terminal, not Claude
    after: str = ""  # anything else to do once the command has run


def _load(path: Path) -> dict | None:
    try:
        return claude_permissions.load(path)
    except (OSError, ValueError):
        return None


def _hook_entries(settings: dict, event: str):
    """(group, hook) for each command hook under hooks.<event>."""
    hooks = settings.get("hooks")
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    for g in groups if isinstance(groups, list) else []:
        for h in g.get("hooks", []) if isinstance(g, dict) and isinstance(g.get("hooks"), list) else []:
            if isinstance(h, dict) and isinstance(h.get("command"), str):
                yield g, h


def _python_of(command: str) -> str | None:
    """The Python the hook was installed with (its first word), so a check run
    from another Python doesn't call the hook out of date for that alone."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    return words[0] if words else None


def rules_todo(home: Path | None = None) -> Todo | None:
    targets = install_rules.default_targets(home)
    installed = any(install_rules.START in (install_rules.read_text(p) or "") for p in targets)
    if not installed:
        return None
    if install_rules.all_current(targets) and install_rules.skills_current(home):
        return None
    return Todo("rules", "The working rules or skills are older than this checkout.",
                "python machine_setup.py rules", person=False)


def permissions_todo(home: Path | None = None) -> Todo | None:
    settings = _load(claude_permissions.default_path(home))
    if not settings:
        return None
    perms = settings.get("permissions")
    if not isinstance(perms, dict):
        return None
    wanted = claude_permissions.wanted_rules()
    have = [r for key, items in wanted.items() for r in items
            if isinstance(perms.get(key), list) and r in perms[key]]
    if not have:
        return None   # never added on this machine
    try:
        _, added = claude_permissions.merge(settings, wanted)
    except ValueError:
        return None
    if not added:
        return None
    return Todo("permissions", "Claude Code's permission rules are missing some this release adds.",
                "python machine_setup.py permissions", person=True,
                after="then start a new Claude session")


def hook_todos(home: Path | None = None) -> list[Todo]:
    """The session-start update check: out of date in Claude, or missing or
    out of date in Codex when Claude has it."""
    settings = _load(claude_permissions.default_path(home))
    if not settings:
        return []
    ours = [h for _g, h in _hook_entries(settings, "SessionStart")
            if all(m in h["command"] for m in session_hook.MARKS)]
    if not ours:
        return []   # never added on this machine
    py = _python_of(ours[0]["command"])
    command = session_hook.hook_command(python=py)
    todos = []
    try:
        _, claude_behind = session_hook.merge(settings, command)
    except ValueError:
        claude_behind = False
    codex = session_hook.codex_path(home)
    codex_behind = False
    if codex.parent.is_dir():
        current = _load(codex)
        if current is not None:
            extra = {"commandWindows": session_hook.codex_windows_command(python=py)}
            try:
                _, codex_behind = session_hook.merge(current, command, extra)
            except ValueError:
                codex_behind = False
    if claude_behind or codex_behind:
        where = " and ".join(n for n, b in (("Claude Code", claude_behind), ("Codex", codex_behind)) if b)
        todos.append(Todo("hook", f"The update-check hook is missing or out of date in {where}.",
                          "python machine_setup.py hook", person=True,
                          after=CODEX_TRUST if codex_behind else ""))
    return todos


def merge_hook_todo(home: Path | None = None) -> Todo | None:
    settings = _load(claude_permissions.default_path(home))
    if not settings:
        return None
    ours = [(g, h) for g, h in _hook_entries(settings, "PreToolUse")
            if h["command"].endswith(merge_hook.OWNER_MARK)]
    if not ours:
        return None   # never added on this machine
    group, hook = ours[0]
    want = {"type": "command", "timeout": 60,
            "command": merge_hook.hook_command(python=_python_of(hook["command"]))}
    if len(ours) == 1 and hook == want and group.get("matcher") == merge_hook.MATCHER:
        return None
    return Todo("merge-hook", "The merge hook is out of date.",
                "python machine_setup.py merge-hook", person=True)


def todos(home: Path | None = None) -> list[Todo]:
    found = [rules_todo(home), permissions_todo(home), *hook_todos(home), merge_hook_todo(home)]
    return [t for t in found if t is not None]


def report(items: list[Todo], repo: Path, out=print) -> None:
    """The full list, for the end of `update` and `check`."""
    if not items:
        out("[ok] The rules, skills, permissions and hooks on this machine match this checkout.")
        return
    out(f"Still to do on this machine (from {repo}):")
    for t in items:
        who = "you run this in your own terminal, not Claude" if t.person else "Claude can run this after your yes"
        out(f"  - {t.what}")
        out(f"      {t.command}   ({who})")
        if t.after:
            out(f"      {t.after}")
    if any(not t.person for t in items):
        out("Claude: run the rules step with --dry-run, show the person the change, and run it")
        out("with --yes only after they say yes.")


def one_line(items: list[Todo], repo: Path) -> str:
    """The session-start notice, when no newer release is out but something here is behind."""
    names = ", ".join(t.name for t in items)
    return (f"Straker's AI builder setup: this machine is behind its checkout ({names}). "
            f"To see what to run, run: python machine_setup.py update  (in {repo})")
