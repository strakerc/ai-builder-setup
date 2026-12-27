"""Where Claude Code and Codex keep their files on this machine.

~/.claude and ~/.codex, unless CLAUDE_CONFIG_DIR or CODEX_HOME says otherwise.
What each tool does with its variable, tested against the real tools:

- Claude Code uses CLAUDE_CONFIG_DIR whenever it's set, and creates the folder
  if it's missing. It doesn't expand ~. Set but empty means the folder it was
  started in.
- Codex takes an unset or empty CODEX_HOME as ~/.codex. It doesn't expand ~.
  It refuses to start when CODEX_HOME names a missing folder, or a file.

So a relative path (~/x is one too) means a different folder depending on where
the tool is started. No step can know which, so it raises FolderError instead of
writing to a folder the tool may not read.
"""

from __future__ import annotations

import os
from pathlib import Path


class FolderError(ValueError):
    """A variable doesn't name one folder. The message is a sentence for the person."""


def _absolute(name: str, value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise FolderError(f"{name} is '{value}', which isn't a full path, so set it to one (without ~) or unset it.")
    return path


def claude_dir(home: Path | None = None) -> Path:
    """Claude Code's folder. With home, the one under it, whatever the variable says."""
    value = os.environ.get("CLAUDE_CONFIG_DIR") if home is None else None
    if value is None:
        return (home or Path.home()) / ".claude"
    if not value:
        raise FolderError("CLAUDE_CONFIG_DIR is set but empty, so set it to a full path or unset it.")
    path = _absolute("CLAUDE_CONFIG_DIR", value)
    if os.path.exists(path) and not os.path.isdir(path):
        raise FolderError(f"CLAUDE_CONFIG_DIR is '{value}', which isn't a folder, so set it to one or unset it.")
    return path


def codex_dir(home: Path | None = None) -> Path:
    """Codex's folder. With home, the one under it, whatever the variable says."""
    value = os.environ.get("CODEX_HOME") if home is None else None
    if not value:
        return (home or Path.home()) / ".codex"
    path = _absolute("CODEX_HOME", value)
    if not os.path.isdir(path):
        raise FolderError(f"CODEX_HOME is '{value}', which isn't a folder that exists, so create it or unset CODEX_HOME.")
    return path
