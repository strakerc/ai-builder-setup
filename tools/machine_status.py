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
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

from tools import claude_permissions, hook_entry, install_rules, merge_hook, names_hook, session_hook

REPO = Path(__file__).resolve().parent.parent
PY = "python" if os.name == "nt" else "python3"   # what the guides tell people to type; many Linux systems have no `python`

CODEX_TRUST = ("then trust it in the Codex CLI: run `codex` in a terminal and type /hooks "
               "(the ChatGPT and Codex desktop apps don't have /hooks)")


@dataclass
class Todo:
    name: str        # short name, for the one-line session-start notice
    what: str        # what's behind
    command: str     # the machine_setup.py step that fixes it
    person: bool     # True: the person runs it in their own terminal, not Claude
    after: str = ""  # anything else to do once the command has run
    failed: bool = False   # the check itself couldn't run; `what` says why


def _load(path: Path) -> dict:
    """A settings or hooks file; {} when there's none. Raises ValueError when
    it's there but can't be read, so the check reports that rather than
    taking a damaged file for a missing hook."""
    return claude_permissions.load(path)


def _hook_entries(settings: dict, event: str):
    """(group, hook) for each command hook under hooks.<event>."""
    hooks = settings.get("hooks")
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    for g in groups if isinstance(groups, list) else []:
        for h in g.get("hooks", []) if isinstance(g, dict) and isinstance(g.get("hooks"), list) else []:
            if isinstance(h, dict) and isinstance(h.get("command"), str):
                yield g, h


PS_WORD = re.compile(r"'((?:[^']|'')*)'|(\S+)")


def shell_words(command: str) -> list[str]:
    """Split a hook command the way the shell that runs it would.

    Commands starting with & are PowerShell (Codex on Windows), where a ' in
    a path is written ''. The rest are POSIX shell, as shlex.quote wrote them."""
    text = command.strip().replace("\\", "/")
    if text.startswith("&"):
        return [q.replace("''", "'") if q or not u else u for q, u in PS_WORD.findall(text)]
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _runs(command: object, script: Path, args: list[str]) -> bool:
    """True when the hook command runs this checkout's script with these args.

    The command must be Python, then the script, then exactly these args.
    Which Python, the quoting, slashes and (on Windows) case don't matter, so
    a working hook isn't called out of date because it was added from
    another Python. Anything else, such as a command that only prints the
    path, doesn't count."""
    if not isinstance(command, str):
        return False
    words = shell_words(command)
    if words and words[0] == "&":
        words = words[1:]
    if len(words) != 2 + len(args):
        return False
    if not hook_entry.is_python(words[0]):
        return False
    return hook_entry.norm(words[1]) == hook_entry.norm(script.as_posix()) and words[2:] == args


def _claude_current(hook: dict, script: Path, args: list[str], home: Path | None) -> bool:
    """True when a Claude Code hook is in the form this release writes: started
    without a shell, or a shell command where that was tested and didn't work."""
    if "args" in hook:
        return hook_entry.runs(hook, script, args)
    from tools import releases       # here, because releases imports this module
    return bool(releases.load_state(home).get("shell_hooks")) and _runs(hook["command"], script, args)


def _has(text: str, mark: str) -> bool:
    return mark.casefold() in text.casefold() if os.name == "nt" else mark in text


# ---------------------------------------------------------------- checks

def rules_todo(home: Path | None = None) -> Todo | None:
    """Listed when a rules file this machine has is older than the checkout,
    or when a skill folder that has the skills is missing one or has an old one.
    A file or folder the person said no to isn't checked."""
    rules = install_rules.RULES_FILE.read_text(encoding="utf-8")
    version = install_rules.checkout_version()
    behind = False
    for path in install_rules.default_targets(home):
        # Only older counts: a block edited by hand was the person's choice,
        # and the rules step asks about it when they next run it.
        if install_rules.block_state(install_rules.read_text(path), rules, version) == "older":
            behind = True
    by_root: dict[Path, list[tuple[Path, Path]]] = {}
    for src, dest in install_rules.skill_targets(home):
        by_root.setdefault(dest.parent.parent, []).append((src, dest))
    for pairs in by_root.values():
        if not any(dest.exists() for _src, dest in pairs):
            continue   # this agent's skills were never installed
        for src, dest in pairs:
            old = install_rules.read_text(dest)
            if old is None or old != install_rules.skill_text(src, old):
                behind = True
    if not behind:
        return None
    return Todo("rules", "The working rules or skills are older than this checkout.",
                f"{PY} machine_setup.py rules", person=False)


def permissions_todo(home: Path | None = None) -> Todo | None:
    """Listed when the permission rules for a shell were added here (most of
    them are present) and this release adds more."""
    settings = _load(claude_permissions.default_path(home))
    perms = settings.get("permissions")
    if not isinstance(perms, dict):
        return None
    wanted = claude_permissions.wanted_rules()

    def present(rule: str, key: str) -> bool:
        return isinstance(perms.get(key), list) and rule in perms[key]

    missing = []
    for tool in claude_permissions.SHELL_TOOLS:
        mine = [(key, r) for key, items in wanted.items() for r in items if r.startswith(f"{tool}(")]
        have = sum(present(r, key) for key, r in mine)
        if mine and have * 2 > len(mine):   # most of them: added by the step, not by hand
            missing += [r for key, r in mine if not present(r, key)]
            missing += [r for r in claude_permissions.ALLOW_TOOLS if not present(r, "allow")]
    if not missing:
        return None
    return Todo("permissions", "Claude Code's permission rules are missing some this release adds.",
                f"{PY} machine_setup.py permissions", person=True,
                after="then start a new Claude session")


def _session_hooks(settings: dict) -> list[dict]:
    """This setup's update-check entries in a settings.json or hooks.json."""
    return [h for _g, h in _hook_entries(settings, "SessionStart")
            if all(_has(hook_entry.text(h), m) for m in session_hook.MARKS)]


def hook_todos(home: Path | None = None, repo: Path = REPO) -> list[Todo]:
    """The session-start update check, in Claude Code and in Codex: listed when
    it runs another checkout's script, or when Claude Code has it and Codex
    (set up on this machine) doesn't."""
    script, args = repo / "machine_setup.py", ["update", "--notify"]
    claude = _session_hooks(_load(claude_permissions.default_path(home)))
    codex_file = session_hook.codex_path(home)
    codex_set_up = codex_file.parent.is_dir()
    codex = _session_hooks(_load(codex_file)) if codex_set_up else []
    if not claude and not codex:
        return []   # never added on this machine
    # Missing from Claude Code with only Codex having it means the person said
    # no to it there, so only an out-of-date Claude hook counts. Missing from
    # Codex while Claude has it is how releases before 1.3.0 left machines.
    claude_behind = bool(claude) and not (len(claude) == 1 and _claude_current(claude[0], script, args, home))
    codex_behind = codex_set_up and not (
        len(codex) == 1 and _runs(codex[0]["command"], script, args)
        and _runs(codex[0].get("commandWindows"), script, args))
    if not (claude_behind or codex_behind):
        return []
    where = " and ".join(n for n, b in (("Claude Code", claude_behind), ("Codex", codex_behind)) if b)
    return [Todo("hook", f"The update-check hook is missing or out of date in {where}.",
                 f"{PY} machine_setup.py hook", person=True,
                 after=CODEX_TRUST if codex_behind else "")]


def merge_hook_todo(home: Path | None = None, repo: Path = REPO) -> Todo | None:
    settings = _load(claude_permissions.default_path(home))
    ours = [(g, h) for g, h in _hook_entries(settings, "PreToolUse")
            if merge_hook.is_ours(h)]
    if not ours:
        return None   # never added on this machine
    script, mark = repo / "tools" / "merge_hook.py", merge_hook.OWNER_MARK
    in_place = all(g.get("matcher") == merge_hook.MATCHER for g, _h in ours)
    hooks = [h for _g, h in ours]
    if in_place and len(hooks) == 1 and "args" not in hooks[0] and _claude_current(hooks[0], script, [mark], home):
        return None

    def rest(h: dict) -> dict:       # everything but which Python runs it
        return {k: v for k, v in h.items() if k not in ("command", "args")}
    wanted = merge_hook.claude_hooks(repo=repo)
    if in_place and len(hooks) == len(wanted) and all(
            hook_entry.same_args(h, w) and rest(h) == rest(w) for h, w in zip(hooks, wanted)):
        return None
    checks = [h for h in hooks if merge_hook.CAN_START not in h.get("args", [])]
    what = "The merge hook is out of date." if len(checks) < 2 else "The merge hook is in settings.json more than once."
    return Todo("merge-hook", what, f"{PY} machine_setup.py merge-hook", person=True)


def names_hook_todo(home: Path | None = None, repo: Path = REPO) -> Todo | None:
    """The names reminder, in Claude Code and in Codex: listed when it runs a
    script other than this checkout's."""
    script = hook_entry.norm((repo / names_hook.SCRIPT).as_posix())

    def ours(path: Path) -> list[dict]:
        try:
            settings = _load(path)
        except ValueError:
            return []        # the checks above report a file that can't be read
        return [h for _g, h in _hook_entries(settings, names_hook.EVENT)
                if names_hook.OWNER_MARK in hook_entry.text(h)]

    def runs_it(command: object) -> bool:
        return isinstance(command, str) and script in map(hook_entry.norm, shell_words(command))
    behind = [h for h in ours(claude_permissions.default_path(home))
              if not (hook_entry.same_args(h, names_hook.claude_entry(repo=repo)) if "args" in h
                      else runs_it(h.get("command")))]
    behind += [h for h in ours(session_hook.codex_path(home))
               if not (runs_it(h.get("command")) and runs_it(h.get("commandWindows")))]
    if not behind:
        return None
    return Todo("names-hook", "The names reminder runs another copy of this setup.",
                f"{PY} machine_setup.py names-hook", person=True, after=CODEX_TRUST if "commandWindows" in behind[-1] else "")


CHECKS = (("rules", "working rules and skills", rules_todo),
          ("permissions", "permission rules", permissions_todo),
          ("hook", "update-check hook", hook_todos),
          ("merge-hook", "merge hook", merge_hook_todo),
          ("names-hook", "names reminder", names_hook_todo))


def todos(home: Path | None = None) -> list[Todo]:
    """Every check's finding. A check that can't run (a damaged settings or
    rules file, say) is listed as such, and the other checks still run."""
    found: list[Todo] = []
    for step, label, check in CHECKS:
        try:
            result = check(home)
        except Exception as e:
            found.append(Todo(step, f"Couldn't check the {label}: {e}",
                              f"{PY} machine_setup.py {step} --dry-run", person=False, failed=True))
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
        if t.failed:
            who = "shows the problem and changes nothing"
        elif t.person:
            who = "you run this in your own terminal, not Claude"
        else:
            who = "Claude can run this after your yes"
        out(f"  - {t.what}")
        out(f"      {t.command}   ({who})")
        if t.after:
            out(f"      {t.after}")
    if any(not t.person and not t.failed for t in items):
        out("Claude: run the rules step with --dry-run, show the person the change, and only after they")
        out("say yes run the `rules --yes --plan ...` line it ends with.")


def one_line(items: list[Todo], repo: Path) -> str:
    """The session-start notice, when no newer release is out but something here is behind."""
    names = ", ".join(t.name for t in items)
    return (f"Straker's AI builder setup: this machine is behind its checkout ({names}). "
            f"To see what to run, run: {PY} machine_setup.py update --status  (in {repo})")
