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

import os
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from tools import claude_permissions, install_rules, merge_hook, session_hook

REPO = Path(__file__).resolve().parent.parent
PY = "python3" if sys.platform == "darwin" else "python"   # what the guides tell people to type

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


def _norm(path: str) -> str:
    """A path as text, for comparing: forward slashes, and on Windows any case."""
    text = path.replace("\\", "/")
    return text.casefold() if os.name == "nt" else text


def _runs(command: object, script: Path) -> bool:
    """True when the hook command runs this checkout's script.

    Compares only the script's path, not the Python that runs it or how the
    command is quoted, so a hook that works isn't called out of date because
    it was added from another Python or with backslashes."""
    if not isinstance(command, str):
        return False
    try:
        words = shlex.split(command.replace("\\", "/"))
    except ValueError:
        words = command.replace("\\", "/").split()
    want = _norm(script.as_posix())
    return any(_norm(w) == want for w in words)


def rules_todo(home: Path | None = None) -> Todo | None:
    targets = install_rules.default_targets(home)
    installed = any(install_rules.START in (install_rules.read_text(p) or "") for p in targets)
    installed = installed or any(dest.exists() for _src, dest in install_rules.skill_targets(home))
    if not installed:
        return None
    if install_rules.all_current(targets) and install_rules.skills_current(home):
        return None
    return Todo("rules", "The working rules or skills are older than this checkout.",
                f"{PY} machine_setup.py rules", person=False)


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
    total = sum(len(items) for items in wanted.values())
    if len(have) * 2 < total:
        return None   # never added here (a few matching rules can be ones the person added by hand)
    try:
        _, added = claude_permissions.merge(settings, wanted)
    except ValueError:
        return None
    if not added:
        return None
    return Todo("permissions", "Claude Code's permission rules are missing some this release adds.",
                f"{PY} machine_setup.py permissions", person=True,
                after="then start a new Claude session")


def _session_hooks(settings: dict | None) -> list[dict]:
    """This setup's update-check entries in a settings.json or hooks.json."""
    if not settings:
        return []
    return [h for _g, h in _hook_entries(settings, "SessionStart")
            if all(m in h["command"] for m in session_hook.MARKS)]


def hook_todos(home: Path | None = None, repo: Path = REPO) -> list[Todo]:
    """The session-start update check, in Claude Code and in Codex: listed when
    it runs another checkout's script, or when Claude Code has it and Codex
    (set up on this machine) doesn't."""
    script = repo / "machine_setup.py"
    claude = _session_hooks(_load(claude_permissions.default_path(home)))
    codex_file = session_hook.codex_path(home)
    codex_set_up = codex_file.parent.is_dir()
    codex = _session_hooks(_load(codex_file)) if codex_set_up else []
    if not claude and not codex:
        return []   # never added on this machine
    # Missing from Claude Code with only Codex having it means the person said
    # no to it there, so only an out-of-date Claude hook counts. Missing from
    # Codex while Claude has it is how releases before 1.3.0 left machines.
    claude_behind = bool(claude) and not any(_runs(h["command"], script) for h in claude)
    codex_behind = codex_set_up and not any(
        _runs(h["command"], script) and _runs(h.get("commandWindows"), script) for h in codex)
    if not (claude_behind or codex_behind):
        return []
    where = " and ".join(n for n, b in (("Claude Code", claude_behind), ("Codex", codex_behind)) if b)
    return [Todo("hook", f"The update-check hook is missing or out of date in {where}.",
                 f"{PY} machine_setup.py hook", person=True,
                 after=CODEX_TRUST if codex_behind else "")]


def merge_hook_todo(home: Path | None = None, repo: Path = REPO) -> Todo | None:
    settings = _load(claude_permissions.default_path(home))
    if not settings:
        return None
    ours = [(g, h) for g, h in _hook_entries(settings, "PreToolUse")
            if h["command"].endswith(merge_hook.OWNER_MARK)]
    if not ours:
        return None   # never added on this machine
    script = repo / "tools" / "merge_hook.py"
    if any(_runs(h["command"], script) and g.get("matcher") == merge_hook.MATCHER for g, h in ours):
        return None
    return Todo("merge-hook", "The merge hook is out of date.",
                f"{PY} machine_setup.py merge-hook", person=True)


def todos(home: Path | None = None) -> list[Todo]:
    """Every check's finding. A check that fails (a damaged settings or rules
    file, say) is skipped, so it can't hide what the others found."""
    found: list[Todo] = []
    for check in (rules_todo, permissions_todo, hook_todos, merge_hook_todo):
        try:
            result = check(home)
        except Exception:
            continue
        found.extend(result if isinstance(result, list) else [result] if result else [])
    return found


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
            f"To see what to run, run: {PY} machine_setup.py update --status  (in {repo})")
