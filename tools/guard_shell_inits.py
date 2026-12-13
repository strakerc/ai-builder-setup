"""Make shell-profile init lines skip quietly when their tool isn't installed.

Tools like Atuin write a bare init line into the shell profile:

    atuin init powershell | Out-String | Invoke-Expression     (PowerShell)
    eval "$(atuin init zsh)"                                    (zsh)

If the tool is later uninstalled, or isn't on PATH yet in a terminal that was
open before the install, every new tab prints "The term 'atuin' is not
recognized" (or "command not found"). This wraps each such line in a check
that the command exists, so the profile stays quiet without the tool:

    if (Get-Command atuin -ErrorAction SilentlyContinue) { atuin init powershell | Out-String | Invoke-Expression }
    command -v atuin >/dev/null 2>&1 && eval "$(atuin init zsh)"

Lines that are already guarded, and everything else in the file, are left
alone. A changed file is backed up next to itself first and keeps its line
endings. Missing files are skipped.

Run:  python tools/guard_shell_inits.py <profile> [<profile> ...]
"""

from __future__ import annotations

import re
import shutil
import sys
import time
from pathlib import Path

BOM = b"\xef\xbb\xbf"

# `<tool> init|activate|hook ...` piped into Invoke-Expression (iex), unguarded.
PS_LINE = re.compile(
    r"^(?P<indent>\s*)(?P<line>(?P<tool>[A-Za-z][\w.-]*)(?:\.exe)?\s+(?:init|activate|hook)\b"
    r"[^\r\n]*\|\s*(?:Invoke-Expression|iex)\s*)$",
    re.IGNORECASE,
)
# eval "$(<tool> init|activate|hook ...)" in zsh or bash, unguarded.
SH_LINE = re.compile(
    r"^(?P<indent>\s*)(?P<line>eval\s+\"\$\((?P<tool>[A-Za-z][\w.-]*)\s+(?:init|activate|hook)\b"
    r"[^\r\n]*\)\"\s*)$"
)


def guard_line(line: str) -> str:
    """Return the line guarded if it is a bare init line, else unchanged."""
    m = PS_LINE.match(line)
    if m:
        return (f"{m['indent']}if (Get-Command {m['tool']} -ErrorAction SilentlyContinue) "
                f"{{ {m['line'].rstrip()} }}")
    m = SH_LINE.match(line)
    if m:
        return f"{m['indent']}command -v {m['tool']} >/dev/null 2>&1 && {m['line'].rstrip()}"
    return line


def guard_text(text: str) -> str:
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    return nl.join(guard_line(ln) for ln in lines)


def guard_file(path: Path, out=print) -> bool:
    """Guard one file in place. Returns True if it changed."""
    if not path.is_file():
        return False
    old = path.read_bytes().decode("utf-8-sig")
    had_bom = path.read_bytes().startswith(BOM)
    new = guard_text(old)
    if new == old:
        out(f"[ok] {path}: nothing to guard.")
        return False
    backup = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(path, backup)
    path.write_bytes((BOM if had_bom else b"") + new.encode("utf-8"))
    out(f"Guarded init lines in {path} (backup: {backup.name})")
    return True


def main(argv: list[str]) -> int:
    for arg in argv:
        guard_file(Path(arg).expanduser())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
