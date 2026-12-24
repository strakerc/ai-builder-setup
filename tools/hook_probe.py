"""Writes "ran" to the file it's given. tools/hook_entry.py uses it to test that
Claude Code really starts a hook before this setup relies on it."""

import sys
from pathlib import Path

if __name__ == "__main__":
    Path(sys.argv[1]).write_text("ran", encoding="utf-8")
