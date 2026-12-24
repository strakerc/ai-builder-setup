"""The README's table of what works in Claude Code and in Codex, made from catalog.toml.

Its rows are the [[step]] entries, then every plugin and shared skill in the
catalog. tests/test_tool_table.py fails when the README's copy is out of date.
Rebuild it with:  python tools/tool_table.py
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
START, END = "<!-- tool-table:start -->", "<!-- tool-table:end -->"


def rows(catalog: dict) -> list[tuple[str, str, str]]:
    """(what, in Claude Code, in Codex) for each row."""
    out = [(f"{s['name']} (`{s['command']}`)", s["claude"], s["codex"]) for s in catalog["step"]]
    for it in catalog["item"]:
        specs = [it.get("mac", {}), it.get("windows", {})]
        # A plugin is Claude Code's own format. Shared skills are installed for every agent found.
        if any("detect_plugin" in s for s in specs):
            out.append((it["name"], "Yes", "No"))
        elif any("detect_skill" in s for s in specs):
            out.append((it["name"], "Yes", "Yes"))
    return out


def table(catalog: dict) -> str:
    lines = ["| What | Claude Code | Codex |", "|---|---|---|"]
    lines += ["| " + " | ".join(c.replace("|", "\\|") for c in row) + " |" for row in rows(catalog)]
    return "\n".join(lines)


def updated(readme: str, catalog: dict) -> str:
    """The README with the table between its markers replaced."""
    new, n = re.subn(f"{re.escape(START)}.*?{re.escape(END)}",
                     lambda _m: f"{START}\n{table(catalog)}\n{END}", readme, flags=re.S)
    if n != 1:
        raise ValueError(f"README.md needs exactly one {START} ... {END} pair, and has {n}")
    return new


def main() -> None:
    path = REPO / "README.md"
    catalog = tomllib.loads((REPO / "catalog.toml").read_text(encoding="utf-8"))
    path.write_text(updated(path.read_text(encoding="utf-8"), catalog), encoding="utf-8", newline="\n")
    print("Updated the table in README.md.")


if __name__ == "__main__":
    main()
