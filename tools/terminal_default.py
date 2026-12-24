"""Make PowerShell 7 the profile Windows Terminal opens new tabs with.

Windows Terminal keeps its settings in a settings.json (JSON with comments).
This finds that file, looks up the PowerShell 7 profile's guid (the one
Windows Terminal generates for pwsh, source "Windows.Terminal.PowershellCore"),
and sets "defaultProfile" to it. Only that one value changes: the rest of the
file, comments and line endings included, is left as it was. The file is
backed up next to itself before any change, and running it again changes
nothing once PowerShell 7 is the default.

Run through the runner:  python machine_setup.py fix --step shell
Or directly:             python tools/terminal_default.py            (check only)
                         python tools/terminal_default.py --apply    (make the change)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

PWSH_SOURCE = "Windows.Terminal.PowershellCore"
DEFAULT_KEY = re.compile(r'("defaultProfile"\s*:\s*)"[^"]*"')


def settings_paths(localappdata: str | None = None) -> list[Path]:
    """Every place Windows Terminal (Store, Preview or unpackaged) keeps settings.json."""
    base = Path(localappdata or os.environ.get("LOCALAPPDATA", ""))
    return [
        base / "Packages" / "Microsoft.WindowsTerminal_8wekyb3d8bbwe" / "LocalState" / "settings.json",
        base / "Packages" / "Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe" / "LocalState" / "settings.json",
        base / "Microsoft" / "Windows Terminal" / "settings.json",
    ]


def strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments (outside strings) and trailing commas, so json can read it."""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i:j + 1])
            i = j + 1
        elif text.startswith("//", i):
            while i < n and text[i] not in "\r\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        else:
            out.append(ch)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def parse(text: str) -> dict:
    return json.loads(strip_jsonc(text.lstrip("﻿")))


def profiles(data: dict) -> list[dict]:
    p = data.get("profiles", [])
    p = p.get("list", []) if isinstance(p, dict) else p
    return [x for x in p if isinstance(x, dict)]


def pwsh_guid(data: dict) -> str | None:
    """The guid of the PowerShell 7 profile, or None if Windows Terminal has none."""
    for p in profiles(data):
        if p.get("source") == PWSH_SOURCE and not p.get("hidden"):
            return p.get("guid")
    for p in profiles(data):
        if str(p.get("commandline", "")).lower().rstrip('"').endswith("pwsh.exe") and not p.get("hidden"):
            return p.get("guid")
    return None


def with_default(text: str, guid: str) -> str:
    """text with defaultProfile set to guid, changing nothing else."""
    if DEFAULT_KEY.search(text):
        return DEFAULT_KEY.sub(lambda m: f'{m.group(1)}"{guid}"', text, count=1)
    nl = "\r\n" if "\r\n" in text else "\n"
    brace = text.index("{")
    return text[:brace + 1] + f'{nl}    "defaultProfile": "{guid}",' + text[brace + 1:]


def read_text(path: Path) -> str:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return f.read()


def write_text(path: Path, text: str, old: str | None = None) -> bool:
    """Write the file. False, with nothing written, when it was locked and no
    longer holds old (by default, what it holds now) once the lock cleared."""
    # terminal_default also runs as a script of its own, when tools/ isn't a package on the path.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from tools import file_writes
    return file_writes.write_text(path, text, None if old is None else lambda: read_text(path) == old)


def existing(paths: list[Path] | None = None) -> list[Path]:
    return [p for p in (paths or settings_paths()) if p.is_file()]


def is_default(paths: list[Path] | None = None) -> bool:
    """True when every Windows Terminal found already opens PowerShell 7 by default."""
    found = existing(paths)
    if not found:
        return False
    for path in found:
        try:
            data = parse(read_text(path))
        except (OSError, ValueError):
            return False
        guid = pwsh_guid(data)
        if not guid or data.get("defaultProfile", "").lower() != guid.lower():
            return False
    return True


def apply(dry_run: bool = False, paths: list[Path] | None = None, out=print) -> int:
    """Set PowerShell 7 as the default in each settings.json. Returns an exit code."""
    found = existing(paths)
    if not found:
        out("No Windows Terminal settings.json found. Open Windows Terminal once, then run this again.")
        return 1
    code = 0
    for path in found:
        try:
            text = read_text(path)
            data = parse(text)
        except (OSError, ValueError) as e:
            out(f"{path}: couldn't read it ({e}); left it alone.")
            code = 1
            continue
        guid = pwsh_guid(data)
        if not guid:
            out(f"{path}: no PowerShell 7 profile. Install PowerShell 7 (winget install Microsoft.PowerShell),")
            out("  open Windows Terminal once so it adds the profile, then run this again.")
            code = 1
            continue
        if data.get("defaultProfile", "").lower() == guid.lower():
            out(f"{path}: PowerShell 7 is already the default.")
            continue
        names = {str(p.get("guid", "")).lower(): p.get("name", "?") for p in profiles(data)}
        was = names.get(str(data.get("defaultProfile", "")).lower(), data.get("defaultProfile", "nothing"))
        if dry_run:
            out(f"{path}: would change the default from {was} to PowerShell 7 ({guid}).")
            continue
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bak = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, bak)
        if not write_text(path, with_default(text, guid), text):
            out(f"{path}: another program changed it just now; left it alone. Run this again.")
            code = 1
            continue
        out(f"{path}: default changed from {was} to PowerShell 7. Backup: {bak.name}")
    return code


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--apply" in argv:
        return apply(dry_run=False)
    if "--dry-run" in argv or not argv:
        return apply(dry_run=True)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
