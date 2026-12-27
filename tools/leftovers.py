"""Things earlier versions of this setup, or copies made by hand, left on this machine.

`check` and `update` list them after what's out of date (see machine_status),
each with what to do about it. Nothing here changes or moves anything.

It looks for:
- a skill copied into ~/.claude/skills that an enabled Claude Code plugin also
  has, so Claude Code loads it twice;
- a copy of the working rules outside the marked block, so an agent reads them twice;
- a rules block in ~/.codex/AGENTS.md that Codex doesn't read, because
  AGENTS.override.md is there and wins;
- a hook that runs a file of this setup that no longer exists.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from tools import agent_folders, claude_permissions, install_rules, machine_status, merge_hook, names_hook, session_hook

RULES_TITLE = re.compile(r"^# Working rules[ \t]*\r?$", re.M)
# One whole path to a file of this setup: absolute, or under ~, in the OS's own form.
SETUP_FILE = re.compile(r"(?:[A-Za-z]:/|~/|/)[^\"'$%;|&<>]*ai-builder-setup/[^\"'$%;|&<>]*\.(?:py|ps1|sh)")
GIT_BASH_DRIVE = re.compile(r"^/([A-Za-z])/")      # /c/Users is C:/Users to Git Bash


def _json(path: Path) -> dict:
    """A JSON file's object, or {} when it's missing or damaged (machine_status reports damage)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _plugin_skills(root: Path) -> set[str]:
    """The names of the skills a plugin installed at root gives Claude Code."""
    listed = _json(root / ".claude-plugin" / "plugin.json").get("skills")
    listed = [listed] if isinstance(listed, str) else listed if isinstance(listed, list) else []
    names = set()
    for folder in [root / "skills", *(root / str(p) for p in listed)]:
        names |= {f.parent.name for f in (folder / "SKILL.md", *folder.glob("*/SKILL.md")) if f.is_file()}
    return names


def doubled_skills(home: Path | None) -> list[str]:
    claude = agent_folders.claude_dir(home)
    enabled = _json(claude / "settings.json").get("enabledPlugins")
    plugins = _json(claude / "plugins" / "installed_plugins.json").get("plugins")
    if not isinstance(enabled, dict) or not isinstance(plugins, dict):
        return []
    found = []
    for pid, installs in sorted(plugins.items()):
        if enabled.get(pid) is not True:
            continue
        names: set[str] = set()
        for i in installs if isinstance(installs, list) else []:
            if isinstance(i, dict) and i.get("installPath"):
                names |= _plugin_skills(Path(i["installPath"]))
        for name in sorted(names):
            copy = claude / "skills" / name
            if (copy / "SKILL.md").is_file():
                found.append(f"Claude Code loads the {name} skill twice: from {copy} and from the "
                             f"{pid.split('@')[0]} plugin. If you haven't changed the copy, move it out of "
                             f"{claude / 'skills'}. The plugin keeps working.")
    return found


def stray_rules(home: Path | None) -> list[str]:
    found = []
    for path in install_rules.default_targets(home):
        try:
            text = install_rules.read_text(path) or ""
            block = install_rules.find_block(text)
        except (OSError, ValueError):
            continue                        # machine_status reports it
        if block and RULES_TITLE.search(text[:block.start] + text[block.end:]):
            found.append(f"{path} has a second copy of the working rules, outside the marked block. "
                         "Delete the copy that isn't between the machine-setup marker lines.")
        override = path.with_name("AGENTS.override.md")
        try:
            wins = block and path.name == "AGENTS.md" and (install_rules.read_text(override) or "").strip()
        except (OSError, ValueError):
            continue
        if wins:
            found.append(f"Codex reads {override} instead of {path.name}, so it doesn't see the working rules. "
                         f"Move what you need from it into {path.name}, then rename it.")
    return found


def dead_hooks(home: Path | None) -> list[str]:
    found = []
    for path in (claude_permissions.default_path(home), session_hook.codex_path(home)):
        hooks = _json(path).get("hooks")
        for event, groups in hooks.items() if isinstance(hooks, dict) else []:
            for g in groups if isinstance(groups, list) else []:
                for h in g.get("hooks", []) if isinstance(g, dict) and isinstance(g.get("hooks"), list) else []:
                    if not isinstance(h, dict):
                        continue
                    args = h.get("args")
                    # With args the command is one program; without, it's a line for a shell.
                    words = [str(a) for a in args] if isinstance(args, list) else \
                        machine_status.shell_words(str(h.get("command", "")))
                    if all(m in " ".join(words) for m in session_hook.MARKS) or \
                            {merge_hook.OWNER_MARK, names_hook.OWNER_MARK} & set(words):
                        continue            # a current hook: machine_status checks it
                    for word in words:
                        file = word.replace("\\", "/")
                        if os.name == "nt":
                            file = GIT_BASH_DRIVE.sub(r"\1:/", file)
                        if SETUP_FILE.fullmatch(file) and not Path(file).expanduser().exists():
                            found.append(f"A {event} hook in {path} runs {word}, which is gone. "
                                         "Delete that hook's entry.")
    return found


def find(home: Path | None = None) -> list[str]:
    """One line for each leftover. A check that can't run is skipped: this is a courtesy."""
    found = []
    for check in (doubled_skills, stray_rules, dead_hooks):
        try:
            found += check(home)
        except (OSError, agent_folders.FolderError):
            continue
    return found


def report(found: list[str], out=print) -> None:
    if not found:
        return
    out("Left behind by an earlier setup (nothing was changed):")
    for line in found:
        out(f"  - {line}")
